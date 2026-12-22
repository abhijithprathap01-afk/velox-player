"""Main VLC-style application window integrating playback, VPN/Proxy, and Ping Scanner."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QKeyEvent
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSlider,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from velox_player.network.ping_scanner import (
    PingResult,
    PingScanner,
    PingTarget,
    extract_host_port_from_url,
)
from velox_player.player.engine import BackendKind, MediaEngine, resolve_stream_url
from velox_player.player.playlist import MediaItem, PlaylistStore
from velox_player.vpn.manager import ConnectionState, VpnManager
from velox_player.vpn.profiles import ProfileStore, VpnProfile

from .dialogs import OpenStreamDialog
from .ping_panel import PingScannerPanel
from .vpn_panel import VpnPanel


def _format_ms(ms: int) -> str:
    total_sec = max(0, ms // 1000)
    hours, rem = divmod(total_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours > 0:
        return f"{hours:d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


class _TaskWorker(QObject):
    """Generic background task runner emitting finished(result, error)."""

    finished = Signal(object, str)

    def __init__(self, fn: Callable[[], object]) -> None:
        super().__init__()
        self._fn = fn

    def run(self) -> None:
        try:
            res = self._fn()
            self.finished.emit(res, "")
        except Exception as exc:
            self.finished.emit(None, str(exc))


class MainWindow(QMainWindow):
    """Primary desktop window for VeloxPlayer."""

    _vpn_event_signal = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("VeloxPlayer — Media Player • VPN • Ping Scanner")
        self.resize(1240, 760)
        self.setAcceptDrops(True)

        self.vpn_store = ProfileStore()
        self.vpn_manager = VpnManager()
        self.playlist_store = PlaylistStore()
        self.playlist: list[MediaItem] = self.playlist_store.load()
        self.current_index: int = -1
        self.ping_scanner = PingScanner(samples_per_host=3, timeout_sec=1.3)

        self._active_stream_host: str | None = None
        self._active_stream_port: int | None = None
        self._active_stream_ping_ms: float | None = None
        self._is_seeking: bool = False
        self._is_muted: bool = False
        self._threads: list[QThread] = []

        self._build_ui()
        self._wire_signals()

        self.engine = MediaEngine(self.vlc_surface, self.qt_video_widget)
        self._update_engine_badge()
        self._refresh_playlist_ui()
        self._on_vpn_state_changed()

        # Timers
        self._ui_timer = QTimer(self)
        self._ui_timer.setInterval(500)
        self._ui_timer.timeout.connect(self._tick_playback_ui)
        self._ui_timer.start()

        self._ping_timer = QTimer(self)
        self._ping_timer.setInterval(5000)
        self._ping_timer.timeout.connect(self._poll_active_stream_ping)
        self._ping_timer.start()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        # Top Bar
        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(10, 8, 10, 8)
        top_layout.setSpacing(8)

        brand = QLabel("VeloxPlayer")
        brand.setStyleSheet("font-size: 16px; font-weight: 800; color: #ff7a1a;")
        top_layout.addWidget(brand)

        self.btn_open_file = QPushButton("Open File")
        self.btn_open_stream = QPushButton("Open Stream URL")
        self.btn_open_stream.setObjectName("PrimaryBtn")
        self.btn_toggle_dock = QPushButton("Hide Side Panel")
        self.btn_engine_badge = QPushButton("Engine: Checking...")
        self.vpn_badge = QLabel("VPN: Off")
        self.vpn_badge.setObjectName("VpnBadgeOff")
        self.ping_badge = QLabel("Ping: —")
        self.ping_badge.setObjectName("VpnBadgeOff")

        top_layout.addWidget(self.btn_open_file)
        top_layout.addWidget(self.btn_open_stream)
        top_layout.addStretch()
        top_layout.addWidget(self.ping_badge)
        top_layout.addWidget(self.vpn_badge)
        top_layout.addWidget(self.btn_engine_badge)
        top_layout.addWidget(self.btn_toggle_dock)
        root.addWidget(top_bar)

        # Main Splitter (Video Viewport + Right Dock Tabs)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)

        self.video_stack = QStackedWidget()
        self.video_stack.setMinimumSize(580, 360)

        # Page 0: Idle Welcome Screen
        idle_card = QFrame()
        idle_card.setObjectName("VideoSurface")
        idle_layout = QVBoxLayout(idle_card)
        idle_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        idle_title = QLabel("Ready to Play")
        idle_title.setStyleSheet("font-size: 22px; font-weight: 700; color: #e6edf3;")
        idle_sub = QLabel(
            "Drop any video file here, click 'Open File', or open a network stream.\n"
            "Use the Ping Scanner tab to test VPN nodes & servers before streaming."
        )
        idle_sub.setObjectName("Muted")
        idle_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        idle_layout.addWidget(idle_title)
        idle_layout.addWidget(idle_sub)

        # Page 1: libVLC surface
        self.vlc_surface = QFrame()
        self.vlc_surface.setObjectName("VideoSurface")
        self.vlc_surface.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)

        # Page 2: QtMultimedia fallback widget
        self.qt_video_widget = QVideoWidget()

        self.video_stack.addWidget(idle_card)
        self.video_stack.addWidget(self.vlc_surface)
        self.video_stack.addWidget(self.qt_video_widget)

        # Right Dock Tabs
        self.side_tabs = QTabWidget()
        self.side_tabs.setMinimumWidth(380)

        # Tab 1: Playlist
        playlist_tab = QWidget()
        pl_layout = QVBoxLayout(playlist_tab)
        pl_layout.setContentsMargins(10, 10, 10, 10)
        pl_layout.setSpacing(8)

        pl_actions = QHBoxLayout()
        self.btn_pl_add_file = QPushButton("+ Add Files")
        self.btn_pl_add_url = QPushButton("+ Add Stream")
        self.btn_pl_clear = QPushButton("Clear")
        pl_actions.addWidget(self.btn_pl_add_file)
        pl_actions.addWidget(self.btn_pl_add_url)
        pl_actions.addWidget(self.btn_pl_clear)
        pl_layout.addLayout(pl_actions)

        self.playlist_widget = QListWidget()
        pl_layout.addWidget(self.playlist_widget)

        # Tab 2: VPN & Proxy
        self.vpn_panel = VpnPanel(self.vpn_manager, self.vpn_store)

        # Tab 3: Ping Scanner
        self.ping_panel = PingScannerPanel()

        self.side_tabs.addTab(playlist_tab, "Playlist")
        self.side_tabs.addTab(self.vpn_panel, "VPN & Proxy")
        self.side_tabs.addTab(self.ping_panel, "Ping Scanner")

        self.splitter.addWidget(self.video_stack)
        self.splitter.addWidget(self.side_tabs)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        root.addWidget(self.splitter, stretch=1)

        # Bottom Transport Bar
        ctrl_bar = QFrame()
        ctrl_bar.setObjectName("ControlBar")
        ctrl_layout = QVBoxLayout(ctrl_bar)
        ctrl_layout.setContentsMargins(10, 8, 10, 8)
        ctrl_layout.setSpacing(6)

        # Seek Row
        seek_row = QHBoxLayout()
        self.lbl_pos = QLabel("00:00")
        self.lbl_pos.setMinimumWidth(52)
        self.seek_slider = QSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 0)
        self.lbl_dur = QLabel("00:00")
        self.lbl_dur.setMinimumWidth(52)
        self.lbl_dur.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        seek_row.addWidget(self.lbl_pos)
        seek_row.addWidget(self.seek_slider)
        seek_row.addWidget(self.lbl_dur)
        ctrl_layout.addLayout(seek_row)

        # Buttons Row
        btn_row = QHBoxLayout()
        self.btn_prev = QPushButton("⏮")
        self.btn_play = QPushButton("▶ Play / Pause")
        self.btn_play.setObjectName("PrimaryBtn")
        self.btn_stop = QPushButton("⏹")
        self.btn_next = QPushButton("⏭")

        self.speed_combo = QComboBox()
        self.speed_combo.addItems(["0.5x", "0.75x", "1.0x", "1.25x", "1.5x", "2.0x"])
        self.speed_combo.setCurrentText("1.0x")

        self.btn_tracks = QPushButton("Tracks")
        self.btn_snapshot = QPushButton("Snapshot")
        self.btn_mute = QPushButton("🔊")
        self.vol_slider = QSlider(Qt.Orientation.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(80)
        self.vol_slider.setMaximumWidth(110)
        self.btn_fullscreen = QPushButton("⛶ Fullscreen")

        self.lbl_now_playing = QLabel("No media loaded")
        self.lbl_now_playing.setObjectName("Muted")

        btn_row.addWidget(self.btn_prev)
        btn_row.addWidget(self.btn_play)
        btn_row.addWidget(self.btn_stop)
        btn_row.addWidget(self.btn_next)
        btn_row.addSpacing(8)
        btn_row.addWidget(self.lbl_now_playing, stretch=1)
        btn_row.addWidget(QLabel("Speed:"))
        btn_row.addWidget(self.speed_combo)
        btn_row.addWidget(self.btn_tracks)
        btn_row.addWidget(self.btn_snapshot)
        btn_row.addWidget(self.btn_mute)
        btn_row.addWidget(self.vol_slider)
        btn_row.addWidget(self.btn_fullscreen)
        ctrl_layout.addLayout(btn_row)

        root.addWidget(ctrl_bar)

    def _wire_signals(self) -> None:
        self.btn_open_file.clicked.connect(self._open_files_dialog)
        self.btn_pl_add_file.clicked.connect(self._open_files_dialog)
        self.btn_open_stream.clicked.connect(self._open_stream_dialog)
        self.btn_pl_add_url.clicked.connect(self._open_stream_dialog)
        self.btn_pl_clear.clicked.connect(self._clear_playlist)
        self.btn_toggle_dock.clicked.connect(self._toggle_side_panel)
        self.btn_engine_badge.clicked.connect(self._show_engine_info)

        self.playlist_widget.itemDoubleClicked.connect(self._play_selected_playlist_item)

        self.btn_play.clicked.connect(self._toggle_play_pause)
        self.btn_stop.clicked.connect(self._stop_playback)
        self.btn_prev.clicked.connect(self._play_prev)
        self.btn_next.clicked.connect(self._play_next)

        self.seek_slider.sliderPressed.connect(lambda: setattr(self, "_is_seeking", True))
        self.seek_slider.sliderReleased.connect(self._commit_seek)
        self.vol_slider.valueChanged.connect(lambda v: self.engine.set_volume(v))
        self.btn_mute.clicked.connect(self._toggle_mute)
        self.speed_combo.currentTextChanged.connect(self._on_speed_changed)
        self.btn_tracks.clicked.connect(self._show_tracks_menu)
        self.btn_snapshot.clicked.connect(self._take_snapshot)
        self.btn_fullscreen.clicked.connect(self._toggle_fullscreen)

        # VPN & Ping panel signals
        self.vpn_manager.add_listener(lambda *_args: self._vpn_event_signal.emit())
        self._vpn_event_signal.connect(self._on_vpn_state_changed)

        self.vpn_panel.connect_requested.connect(self._connect_vpn_profile)
        self.vpn_panel.disconnect_requested.connect(self._disconnect_vpn)
        self.ping_panel.scan_all_requested.connect(self._scan_all_nodes)
        self.ping_panel.pick_fastest_requested.connect(self._pick_fastest_and_connect)
        self.ping_panel.connect_node_requested.connect(self._connect_profile_by_id)

    def _run_background(self, fn: Callable[[], object], on_done: Callable[[object, str], None]) -> None:
        thread = QThread(self)
        worker = _TaskWorker(fn)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)

        def _cleanup(res: object, err: str) -> None:
            on_done(res, err)
            thread.quit()
            worker.deleteLater()
            thread.deleteLater()
            if thread in self._threads:
                self._threads.remove(thread)

        worker.finished.connect(_cleanup)
        self._threads.append(thread)
        thread.start()

    def _update_engine_badge(self) -> None:
        if self.engine.backend == BackendKind.LIBVLC:
            self.btn_engine_badge.setText("Engine: libVLC")
            self.btn_engine_badge.setStyleSheet("color: #56d364;")
        else:
            self.btn_engine_badge.setText("Engine: QtFallback (Install VLC)")
            self.btn_engine_badge.setStyleSheet("color: #f0b429;")

    def _show_engine_info(self) -> None:
        if self.engine.backend == BackendKind.LIBVLC:
            QMessageBox.information(
                self,
                "Media Engine: libVLC",
                "libVLC is active. Full codec support (MKV, HEVC, RTSP, HLS) and per-app SOCKS5/HTTP proxy routing are enabled.",
            )
        else:
            QMessageBox.information(
                self,
                "QtMultimedia Fallback Active",
                "VLC Desktop (libvlc.dll) was not detected on this system, so VeloxPlayer is running with QtMultimedia fallback.\n\n"
                "To unlock full VLC codecs, MKV/RTSP streaming, snapshots, and libVLC proxy routing, install VLC:\n"
                "  winget install VideoLAN.VLC\n\n"
                f"Detail: {self.engine.vlc_error or 'libvlc.dll not found'}",
            )

    def _toggle_side_panel(self) -> None:
        visible = not self.side_tabs.isVisible()
        self.side_tabs.setVisible(visible)
        self.btn_toggle_dock.setText("Hide Side Panel" if visible else "Show Side Panel")

    def _open_files_dialog(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Open Media Files",
            "",
            "Media Files (*.mp4 *.mkv *.avi *.mov *.webm *.mp3 *.flac *.wav *.m3u8);;All Files (*.*)",
        )
        if not files:
            return
        first_new = len(self.playlist)
        for path in files:
            self.playlist.append(MediaItem.from_source(path))
        self.playlist_store.save(self.playlist)
        self._refresh_playlist_ui()
        self._play_index(first_new)

    def _open_stream_dialog(self) -> None:
        dlg = OpenStreamDialog(self, auto_pick_default=self.ping_panel.auto_ping_chk.isChecked())
        if not dlg.exec():
            return
        raw_url = dlg.url_edit.text().strip()
        if not raw_url:
            return
        title = dlg.title_edit.text().strip() or None
        use_ytdlp = dlg.resolve_ytdlp_chk.isChecked()
        pick_fastest = dlg.pick_fastest_chk.isChecked()

        if pick_fastest and self.vpn_panel.profiles:
            self.lbl_now_playing.setText("Scanning VPN/Proxy nodes for fastest route...")
            self._pick_fastest_and_connect(
                on_connected=lambda: self._resolve_and_play_stream(raw_url, title, use_ytdlp)
            )
        else:
            self._resolve_and_play_stream(raw_url, title, use_ytdlp)

    def _resolve_and_play_stream(self, raw_url: str, title: str | None, use_ytdlp: bool) -> None:
        proxy = self.vpn_manager.active_proxy_profile
        proxy_url = proxy.to_proxy_url(include_auth=True) if proxy else None
        is_direct_media = raw_url.lower().split("?")[0].endswith(
            (".mp4", ".mkv", ".webm", ".m3u8", ".mp3", ".ts")
        ) or raw_url.lower().startswith(("rtsp://", "rtmp://", "udp://"))

        if use_ytdlp and not is_direct_media:
            self.lbl_now_playing.setText("Resolving stream URL...")

            def _job() -> tuple[str, str | None]:
                return resolve_stream_url(raw_url, proxy_url=proxy_url)

            def _done(res: object, err: str) -> None:
                if err or not isinstance(res, tuple):
                    final_url, resolved_title = raw_url, title
                else:
                    final_url, resolved_title = res
                self._enqueue_and_play(final_url, title or resolved_title)

            self._run_background(_job, _done)
        else:
            self._enqueue_and_play(raw_url, title)

    def _enqueue_and_play(self, source: str, title: str | None) -> None:
        item = MediaItem.from_source(source, title=title)
        self.playlist.append(item)
        self.playlist_store.save(self.playlist)
        self._refresh_playlist_ui()
        self._play_index(len(self.playlist) - 1)

    def _refresh_playlist_ui(self) -> None:
        self.playlist_widget.clear()
        for idx, item in enumerate(self.playlist):
            prefix = "▶ " if idx == self.current_index else ""
            tag = " [STREAM]" if item.is_stream else ""
            self.playlist_widget.addItem(QListWidgetItem(f"{prefix}{item.title}{tag}"))

    def _clear_playlist(self) -> None:
        self.engine.stop()
        self.playlist.clear()
        self.current_index = -1
        self.playlist_store.save(self.playlist)
        self._refresh_playlist_ui()
        self.video_stack.setCurrentIndex(0)
        self.lbl_now_playing.setText("No media loaded")

    def _play_selected_playlist_item(self) -> None:
        row = self.playlist_widget.currentRow()
        if 0 <= row < len(self.playlist):
            self._play_index(row)

    def _play_index(self, idx: int) -> None:
        if not (0 <= idx < len(self.playlist)):
            return
        self.current_index = idx
        item = self.playlist[idx]
        self._refresh_playlist_ui()

        self.video_stack.setCurrentIndex(1 if self.engine.backend == BackendKind.LIBVLC else 2)
        self.engine.play(item.source)
        self.lbl_now_playing.setText(item.title)

        if item.is_stream:
            try:
                host, port = extract_host_port_from_url(item.source)
                self._active_stream_host = host
                self._active_stream_port = port
                self._poll_active_stream_ping()
            except ValueError:
                self._active_stream_host = None
                self._active_stream_port = None
        else:
            self._active_stream_host = None
            self._active_stream_port = None
            self._active_stream_ping_ms = None
            self.ping_badge.setText("Ping: Local")
            self.ping_badge.setObjectName("VpnBadgeOff")
            self.ping_badge.style().polish(self.ping_badge)

    def _toggle_play_pause(self) -> None:
        if self.current_index == -1 and self.playlist:
            self._play_index(0)
            return
        self.engine.toggle_pause()

    def _stop_playback(self) -> None:
        self.engine.stop()
        self.seek_slider.setValue(0)
        self.lbl_pos.setText("00:00")

    def _play_prev(self) -> None:
        if self.playlist and self.current_index > 0:
            self._play_index(self.current_index - 1)

    def _play_next(self) -> None:
        if self.playlist and self.current_index + 1 < len(self.playlist):
            self._play_index(self.current_index + 1)

    def _commit_seek(self) -> None:
        self._is_seeking = False
        self.engine.seek_ms(self.seek_slider.value())

    def _toggle_mute(self) -> None:
        self._is_muted = not self._is_muted
        self.engine.set_muted(self._is_muted)
        self.btn_mute.setText("🔇" if self._is_muted else "🔊")

    def _on_speed_changed(self, text: str) -> None:
        try:
            rate = float(text.rstrip("x"))
            self.engine.set_rate(rate)
        except ValueError:
            pass

    def _show_tracks_menu(self) -> None:
        menu = QMenu(self)
        audio_tracks = self.engine.get_audio_tracks()
        sub_tracks = self.engine.get_subtitle_tracks()

        audio_menu = menu.addMenu("Audio Track")
        if audio_tracks:
            for tid, name in audio_tracks:
                act = audio_menu.addAction(name)
                act.triggered.connect(lambda _c=False, t=tid: self.engine.set_audio_track(t))
        else:
            audio_menu.addAction("(Unavailable / Default)").setEnabled(False)

        sub_menu = menu.addMenu("Subtitle Track")
        if sub_tracks:
            for tid, name in sub_tracks:
                act = sub_menu.addAction(name)
                act.triggered.connect(lambda _c=False, t=tid: self.engine.set_subtitle_track(t))
        else:
            sub_menu.addAction("(None)").setEnabled(False)

        menu.exec(self.btn_tracks.mapToGlobal(self.btn_tracks.rect().topLeft()))

    def _take_snapshot(self) -> None:
        if self.engine.backend != BackendKind.LIBVLC:
            QMessageBox.information(self, "Snapshot", "Snapshots require the libVLC backend.")
            return
        shots_dir = Path.home() / "Pictures" / "VeloxPlayer"
        shots_dir.mkdir(parents=True, exist_ok=True)
        out_path = shots_dir / f"snapshot_{int(time.time())}.png"
        if self.engine.take_snapshot(out_path):
            QMessageBox.information(self, "Snapshot Saved", f"Saved to:\n{out_path}")
        else:
            QMessageBox.warning(self, "Snapshot Failed", "Start video playback before taking a snapshot.")

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self.side_tabs.setVisible(True)
        else:
            self.side_tabs.setVisible(False)
            self.showFullScreen()

    def _tick_playback_ui(self) -> None:
        dur = self.engine.get_duration_ms()
        pos = self.engine.get_position_ms()
        if dur > 0:
            if self.seek_slider.maximum() != dur:
                self.seek_slider.setRange(0, dur)
            if not self._is_seeking:
                self.seek_slider.setValue(min(pos, dur))
            self.lbl_pos.setText(_format_ms(pos))
            self.lbl_dur.setText(_format_ms(dur))
        stats = self.engine.get_stream_stats()
        self.ping_panel.update_live_telemetry(
            self._active_stream_host,
            self._active_stream_ping_ms,
            stats.input_bitrate_kbps,
            stats.lost_frames,
        )

    def _poll_active_stream_ping(self) -> None:
        host = self._active_stream_host
        port = self._active_stream_port
        if not host:
            return
        target = PingTarget(id="active-stream", name=host, host=host, port=port, kind="stream")
        scanner = PingScanner(samples_per_host=2, timeout_sec=1.2)

        def _job() -> PingResult:
            return scanner.probe_target(target)

        def _done(res: object, _err: str) -> None:
            if isinstance(res, PingResult) and res.avg_ms is not None:
                self._active_stream_ping_ms = res.avg_ms
                self.ping_badge.setText(f"Ping: {res.avg_ms:.0f} ms")
                self.ping_badge.setObjectName("VpnBadgeOn" if res.avg_ms < 100 else "VpnBadgeOff")
                self.ping_badge.style().polish(self.ping_badge)

        self._run_background(_job, _done)

    # --- VPN & Ping Scanner Coordination ---

    def _connect_vpn_profile(self, profile: VpnProfile, on_done: Callable[[], None] | None = None) -> None:
        def _job() -> tuple[bool, str]:
            return self.vpn_manager.connect(profile)

        def _finished(res: object, err: str) -> None:
            ok, msg = res if isinstance(res, tuple) else (False, err or "Connection failed")
            if ok:
                self.engine.apply_proxy(self.vpn_manager.active_proxy_profile)
                if on_done:
                    on_done()
            else:
                QMessageBox.warning(self, "VPN / Proxy Connection", msg)

        self._run_background(_job, _finished)

    def _connect_profile_by_id(self, profile_id: str) -> None:
        for prof in self.vpn_panel.profiles:
            if prof.id == profile_id:
                self._connect_vpn_profile(prof)
                return

    def _disconnect_vpn(self) -> None:
        self.vpn_manager.disconnect()
        self.engine.apply_proxy(None)

    def _on_vpn_state_changed(self) -> None:
        self.vpn_panel.refresh_status()
        self.vpn_panel.refresh_table()
        state = self.vpn_manager.state
        prof = self.vpn_manager.active_profile
        if state == ConnectionState.CONNECTED and prof is not None:
            ping_txt = f" • {prof.last_ping_ms:.0f}ms" if prof.last_ping_ms is not None else ""
            self.vpn_badge.setText(f"VPN: {prof.name}{ping_txt}")
            self.vpn_badge.setObjectName("VpnBadgeOn")
        elif state == ConnectionState.CONNECTING and prof is not None:
            self.vpn_badge.setText(f"VPN: Connecting {prof.name}...")
            self.vpn_badge.setObjectName("VpnBadgeOff")
        else:
            self.vpn_badge.setText("VPN: Off")
            self.vpn_badge.setObjectName("VpnBadgeOff")
        self.vpn_badge.style().polish(self.vpn_badge)

    def _collect_scan_targets(self) -> list[PingTarget]:
        targets: list[PingTarget] = []
        for prof in self.vpn_panel.profiles:
            targets.append(
                PingTarget(
                    id=f"profile:{prof.id}",
                    name=prof.name,
                    host=prof.host,
                    port=prof.port,
                    kind=prof.kind,
                )
            )
        targets.extend(self.ping_panel.custom_targets)
        if self._active_stream_host:
            targets.append(
                PingTarget(
                    id="active:stream",
                    name=f"Active Stream ({self._active_stream_host})",
                    host=self._active_stream_host,
                    port=self._active_stream_port,
                    kind="stream",
                )
            )
        return targets

    def _scan_all_nodes(self) -> None:
        targets = self._collect_scan_targets()
        self.ping_panel.set_scanning(True)

        def _job() -> list[PingResult]:
            return self.ping_scanner.scan_targets(targets)

        def _done(res: object, _err: str) -> None:
            self.ping_panel.set_scanning(False)
            if not isinstance(res, list):
                return
            self.ping_panel.set_results(res)
            for item in res:
                if item.target_id.startswith("profile:"):
                    prof_id = item.target_id.split(":", 1)[1]
                    self.vpn_panel.update_profile_ping(
                        prof_id, item.avg_ms, item.jitter_ms, item.loss_pct
                    )

        self._run_background(_job, _done)

    def _pick_fastest_and_connect(self, on_connected: Callable[[], None] | None = None) -> None:
        if not self.vpn_panel.profiles:
            QMessageBox.information(
                self,
                "No VPN/Proxy Profiles",
                "Add a WireGuard (.conf), OpenVPN (.ovpn), or SOCKS5/HTTP proxy profile in the 'VPN & Proxy' tab first.",
            )
            if on_connected:
                on_connected()
            return

        targets = [
            PingTarget(
                id=f"profile:{prof.id}",
                name=prof.name,
                host=prof.host,
                port=prof.port,
                kind=prof.kind,
            )
            for prof in self.vpn_panel.profiles
        ]
        self.ping_panel.set_scanning(True)

        def _job() -> list[PingResult]:
            return self.ping_scanner.scan_targets(targets)

        def _done(res: object, _err: str) -> None:
            self.ping_panel.set_scanning(False)
            if not isinstance(res, list):
                return
            self.ping_panel.set_results(res)
            for item in res:
                if item.target_id.startswith("profile:"):
                    self.vpn_panel.update_profile_ping(
                        item.target_id.split(":", 1)[1], item.avg_ms, item.jitter_ms, item.loss_pct
                    )
            best = next((r for r in res if r.reachable and r.target_id.startswith("profile:")), None)
            if best is None:
                QMessageBox.warning(self, "Fastest Node", "No VPN or Proxy profiles were reachable.")
                if on_connected:
                    on_connected()
                return
            best_id = best.target_id.split(":", 1)[1]
            prof = next((p for p in self.vpn_panel.profiles if p.id == best_id), None)
            if prof is not None:
                self._connect_vpn_profile(prof, on_done=on_connected)

        self._run_background(_job, _done)

    # --- Drag & Drop / Shortcuts / Lifecycle ---

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasText():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = event.mimeData().urls()
        added_idx: int | None = None
        for u in urls:
            src = u.toLocalFile() if u.isLocalFile() else u.toString()
            if src:
                if added_idx is None:
                    added_idx = len(self.playlist)
                self.playlist.append(MediaItem.from_source(src))
        if added_idx is not None:
            self.playlist_store.save(self.playlist)
            self._refresh_playlist_ui()
            self._play_index(added_idx)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Space:
            self._toggle_play_pause()
        elif key == Qt.Key.Key_F:
            self._toggle_fullscreen()
        elif key == Qt.Key.Key_M:
            self._toggle_mute()
        elif key == Qt.Key.Key_Right:
            self.engine.seek_ms(self.engine.get_position_ms() + 5000)
        elif key == Qt.Key.Key_Left:
            self.engine.seek_ms(max(0, self.engine.get_position_ms() - 5000))
        elif key == Qt.Key.Key_Up:
            self.vol_slider.setValue(min(100, self.vol_slider.value() + 5))
        elif key == Qt.Key.Key_Down:
            self.vol_slider.setValue(max(0, self.vol_slider.value() - 5))
        elif key == Qt.Key.Key_Escape and self.isFullScreen():
            self._toggle_fullscreen()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        self._ui_timer.stop()
        self._ping_timer.stop()
        self.engine.shutdown()
        self.vpn_manager.disconnect(quiet=True)
        super().closeEvent(event)
