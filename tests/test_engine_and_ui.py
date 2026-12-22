"""Tests for media engine proxy arguments, playlist items, and headless UI smoke check."""

import os

from velox_player.player.engine import build_vlc_args
from velox_player.player.playlist import MediaItem
from velox_player.vpn.profiles import VpnProfile


def test_build_vlc_args_with_socks5_proxy() -> None:
    prof = VpnProfile(
        name="SocksNode",
        kind="socks5",
        host="10.10.0.5",
        port=1080,
        username="alice",
        password="secret",
    )
    args = build_vlc_args(prof, network_caching_ms=1500)
    assert "--network-caching=1500" in args
    assert "--socks=10.10.0.5:1080" in args
    assert "--socks-user=alice" in args
    assert "--socks-pwd=secret" in args


def test_build_vlc_args_with_http_proxy() -> None:
    prof = VpnProfile(name="HttpNode", kind="http", host="127.0.0.1", port=8080)
    args = build_vlc_args(prof)
    assert "--http-proxy=http://127.0.0.1:8080" in args


def test_media_item_from_source() -> None:
    stream = MediaItem.from_source("https://example.com/live/video.m3u8")
    assert stream.is_stream
    assert stream.title == "example.com"

    local = MediaItem.from_source(r"C:\Videos\movie.mkv")
    assert not local.is_stream
    assert local.title == "movie.mkv"


def test_main_window_headless_smoke(monkeypatch) -> None:
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    from velox_player.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    assert win.windowTitle().startswith("VeloxPlayer")
    assert win.side_tabs.count() == 3
    win.close()
    app.processEvents()
