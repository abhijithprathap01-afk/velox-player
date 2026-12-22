"""Unified media playback engine using libVLC with QtMultimedia fallback."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from velox_player.vpn.profiles import VpnProfile


class BackendKind(str, Enum):
    LIBVLC = "libvlc"
    QT_MULTIMEDIA = "qt_multimedia"


@dataclass
class StreamStats:
    """Runtime telemetry for the currently playing stream."""

    input_bitrate_kbps: float = 0.0
    demux_bitrate_kbps: float = 0.0
    lost_frames: int = 0
    lost_audio_buffers: int = 0
    read_bytes: int = 0


def detect_libvlc_path() -> str | None:
    """Locate the directory containing libvlc.dll on Windows or libvlc on POSIX."""
    env_path = os.environ.get("VLC_PATH")
    candidates = [
        env_path,
        r"C:\Program Files\VideoLAN\VLC",
        r"C:\Program Files (x86)\VideoLAN\VLC",
    ]
    for folder in candidates:
        if not folder:
            continue
        dll = Path(folder) / "libvlc.dll"
        if dll.is_file():
            return str(folder)
    return None


def _try_import_vlc() -> tuple[Any | None, str | None]:
    """Safely import python-vlc, adding standard Windows VLC paths if needed."""
    vlc_dir = detect_libvlc_path()
    if os.name == "nt" and vlc_dir and hasattr(os, "add_dll_directory"):
        try:
            os.add_dll_directory(vlc_dir)
        except OSError:
            pass
    try:
        import vlc  # type: ignore

        inst = vlc.Instance("--no-video-title-show")
        if inst is None:
            return None, "libVLC found but failed to create a VLC instance."
        inst.release()
        return vlc, None
    except Exception as exc:
        return None, str(exc)


def build_vlc_args(proxy_profile: VpnProfile | None, network_caching_ms: int = 1200) -> list[str]:
    """Construct libVLC CLI arguments including app-level SOCKS5/HTTP proxy routing."""
    args = [
        "--no-video-title-show",
        f"--network-caching={max(200, int(network_caching_ms))}",
    ]
    if proxy_profile and proxy_profile.is_proxy:
        if proxy_profile.kind == "http":
            args.append(f"--http-proxy={proxy_profile.to_proxy_url(include_auth=True)}")
        elif proxy_profile.kind == "socks5":
            args.append(f"--socks={proxy_profile.endpoint}")
            if proxy_profile.username:
                args.append(f"--socks-user={proxy_profile.username}")
            if proxy_profile.password:
                args.append(f"--socks-pwd={proxy_profile.password}")
    return args


def resolve_stream_url(url: str, proxy_url: str | None = None) -> tuple[str, str | None]:
    """Optionally resolve a web page URL into a direct media stream via yt-dlp."""
    try:
        import yt_dlp  # type: ignore
    except ImportError:
        return url, None

    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "format": "best[ext=mp4]/best",
        "socket_timeout": 10,
    }
    if proxy_url:
        ydl_opts["proxy"] = proxy_url

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if not info:
            return url, None
        if "entries" in info and info["entries"]:
            info = info["entries"][0]
        direct_url = info.get("url") or url
        title = info.get("title")
        return direct_url, title


class MediaEngine:
    """Facade wrapping libVLC (preferred) or QtMultimedia (fallback)."""

    def __init__(self, video_container: Any, qt_video_widget: Any) -> None:
        self._video_container = video_container
        self._qt_video_widget = qt_video_widget
        self._vlc_mod, self.vlc_error = _try_import_vlc()
        self.backend: BackendKind = (
            BackendKind.LIBVLC if self._vlc_mod is not None else BackendKind.QT_MULTIMEDIA
        )

        self._proxy_profile: VpnProfile | None = None
        self._network_caching_ms: int = 1200
        self._volume: int = 80
        self._muted: bool = False
        self._rate: float = 1.0
        self._current_source: str | None = None

        # libVLC objects
        self._vlc_instance: Any = None
        self._vlc_player: Any = None
        self._vlc_media: Any = None

        # QtMultimedia fallback objects
        self._qt_player: Any = None
        self._qt_audio: Any = None

        self._init_backend()

    def _init_backend(self) -> None:
        if self.backend == BackendKind.LIBVLC and self._vlc_mod is not None:
            self._init_vlc_instance()
        else:
            self._init_qt_multimedia()

    def _init_vlc_instance(self) -> None:
        if self._vlc_player is not None:
            try:
                self._vlc_player.stop()
                self._vlc_player.release()
            except Exception:
                pass
        if self._vlc_instance is not None:
            try:
                self._vlc_instance.release()
            except Exception:
                pass

        args = build_vlc_args(self._proxy_profile, self._network_caching_ms)
        self._vlc_instance = self._vlc_mod.Instance(*args)
        self._vlc_player = self._vlc_instance.media_player_new()
        self._attach_vlc_window()
        self.set_volume(self._volume)
        self.set_muted(self._muted)

    def _attach_vlc_window(self) -> None:
        if self._vlc_player is None or self._video_container is None:
            return
        win_id = int(self._video_container.winId())
        if sys.platform.startswith("win"):
            self._vlc_player.set_hwnd(win_id)
        elif sys.platform == "darwin":
            self._vlc_player.set_nsobject(win_id)
        else:
            self._vlc_player.set_xwindow(win_id)

    def _init_qt_multimedia(self) -> None:
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

        self._qt_player = QMediaPlayer(self._qt_video_widget)
        self._qt_audio = QAudioOutput(self._qt_video_widget)
        self._qt_player.setAudioOutput(self._qt_audio)
        self._qt_player.setVideoOutput(self._qt_video_widget)
        self.set_volume(self._volume)
        self.set_muted(self._muted)

    def apply_proxy(self, proxy_profile: VpnProfile | None, caching_ms: int = 1200) -> None:
        """Update app-level proxy configuration for subsequent streams."""
        self._proxy_profile = proxy_profile
        self._network_caching_ms = caching_ms
        if self.backend == BackendKind.LIBVLC and self._vlc_mod is not None:
            was_playing = self.is_playing()
            pos = self.get_position_ms()
            src = self._current_source
            self._init_vlc_instance()
            if src and was_playing:
                self.play(src)
                if pos > 0:
                    self.seek_ms(pos)

    def play(self, source: str) -> None:
        """Load and play a local media path or network stream URL."""
        self._current_source = source
        if self.backend == BackendKind.LIBVLC and self._vlc_instance is not None:
            self._attach_vlc_window()
            media = self._vlc_instance.media_new(source)
            self._vlc_media = media
            self._vlc_player.set_media(media)
            self._vlc_player.play()
            self._vlc_player.set_rate(self._rate)
            self.set_volume(self._volume)
            self.set_muted(self._muted)
        elif self._qt_player is not None:
            from PySide6.QtCore import QUrl

            qurl = QUrl(source) if "://" in source else QUrl.fromLocalFile(source)
            self._qt_player.setSource(qurl)
            self._qt_player.setPlaybackRate(self._rate)
            self._qt_player.play()

    def toggle_pause(self) -> None:
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            self._vlc_player.pause()
        elif self._qt_player is not None:
            from PySide6.QtMultimedia import QMediaPlayer

            if self._qt_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self._qt_player.pause()
            else:
                self._qt_player.play()

    def stop(self) -> None:
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            self._vlc_player.stop()
        elif self._qt_player is not None:
            self._qt_player.stop()

    def is_playing(self) -> bool:
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            return bool(self._vlc_player.is_playing())
        if self._qt_player is not None:
            from PySide6.QtMultimedia import QMediaPlayer

            return self._qt_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        return False

    def seek_ms(self, position_ms: int) -> None:
        pos = max(0, int(position_ms))
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            self._vlc_player.set_time(pos)
        elif self._qt_player is not None:
            self._qt_player.setPosition(pos)

    def get_position_ms(self) -> int:
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            return max(0, int(self._vlc_player.get_time()))
        if self._qt_player is not None:
            return max(0, int(self._qt_player.position()))
        return 0

    def get_duration_ms(self) -> int:
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            return max(0, int(self._vlc_player.get_length()))
        if self._qt_player is not None:
            return max(0, int(self._qt_player.duration()))
        return 0

    def set_volume(self, volume: int) -> None:
        self._volume = max(0, min(100, int(volume)))
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            self._vlc_player.audio_set_volume(self._volume)
        elif self._qt_audio is not None:
            self._qt_audio.setVolume(self._volume / 100.0)

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            self._vlc_player.audio_set_mute(self._muted)
        elif self._qt_audio is not None:
            self._qt_audio.setMuted(self._muted)

    def set_rate(self, rate: float) -> None:
        self._rate = max(0.25, min(4.0, float(rate)))
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            self._vlc_player.set_rate(self._rate)
        elif self._qt_player is not None:
            self._qt_player.setPlaybackRate(self._rate)

    def get_audio_tracks(self) -> list[tuple[int, str]]:
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            tracks = self._vlc_player.audio_get_track_description() or []
            return [(int(tid), name.decode("utf-8", errors="replace") if isinstance(name, bytes) else str(name)) for tid, name in tracks]
        return []

    def set_audio_track(self, track_id: int) -> None:
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            self._vlc_player.audio_set_track(track_id)

    def get_subtitle_tracks(self) -> list[tuple[int, str]]:
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            tracks = self._vlc_player.video_get_spu_description() or []
            return [(int(tid), name.decode("utf-8", errors="replace") if isinstance(name, bytes) else str(name)) for tid, name in tracks]
        return []

    def set_subtitle_track(self, track_id: int) -> None:
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            self._vlc_player.video_set_spu(track_id)

    def take_snapshot(self, output_path: str | Path) -> bool:
        if self.backend == BackendKind.LIBVLC and self._vlc_player is not None:
            res = self._vlc_player.video_take_snapshot(0, str(output_path), 0, 0)
            return res == 0
        return False

    def get_stream_stats(self) -> StreamStats:
        """Read live input/demux bitrates and lost frames when using libVLC."""
        if (
            self.backend == BackendKind.LIBVLC
            and self._vlc_mod is not None
            and self._vlc_media is not None
        ):
            try:
                stats = self._vlc_mod.MediaStats()
                if self._vlc_media.get_stats(stats):
                    return StreamStats(
                        input_bitrate_kbps=float(getattr(stats, "input_bitrate", 0.0)) * 8000.0,
                        demux_bitrate_kbps=float(getattr(stats, "demux_bitrate", 0.0)) * 8000.0,
                        lost_frames=int(getattr(stats, "lost_pictures", 0)),
                        lost_audio_buffers=int(getattr(stats, "lost_abuffers", 0)),
                        read_bytes=int(getattr(stats, "read_bytes", 0)),
                    )
            except Exception:
                pass
        return StreamStats()

    def shutdown(self) -> None:
        try:
            self.stop()
            if self._vlc_player is not None:
                self._vlc_player.release()
            if self._vlc_instance is not None:
                self._vlc_instance.release()
        except Exception:
            pass
