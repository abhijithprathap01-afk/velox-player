"""Tests for multi-server ping scanner, URL extraction, and ping output parsing."""

import socket
import threading

from velox_player.network.ping_scanner import (
    PingScanner,
    PingTarget,
    classify_quality,
    extract_host_port_from_url,
    parse_ping_output,
)


def test_parse_ping_output_windows() -> None:
    sample = (
        "Pinging 1.1.1.1 with 32 bytes of data:\n"
        "Reply from 1.1.1.1: bytes=32 time=18ms TTL=57\n"
        "Reply from 1.1.1.1: bytes=32 time<1ms TTL=57\n"
        "Reply from 1.1.1.1: bytes=32 time=22ms TTL=57\n"
        "Packets: Sent = 3, Received = 3, Lost = 0 (0% loss),\n"
    )
    samples, loss = parse_ping_output(sample, sent_count=3)
    assert samples == [18.0, 0.5, 22.0]
    assert loss == 0.0


def test_extract_host_port_from_url() -> None:
    assert extract_host_port_from_url("https://cdn.example.com/live/stream.m3u8") == (
        "cdn.example.com",
        443,
    )
    assert extract_host_port_from_url("rtsp://192.168.1.50:8554/cam1") == (
        "192.168.1.50",
        8554,
    )


def test_classify_quality() -> None:
    assert classify_quality(20.0, 0.0) == "Excellent"
    assert classify_quality(65.0, 0.0) == "Good"
    assert classify_quality(120.0, 0.0) == "Fair"
    assert classify_quality(220.0, 0.0) == "Poor"
    assert classify_quality(None, 100.0) == "Unreachable"


def test_ping_scanner_ranks_reachable_before_unreachable() -> None:
    # Start an ephemeral local TCP server so the test needs no external network.
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)
    port = srv.getsockname()[1]
    stop_flag = threading.Event()

    def _accept_loop() -> None:
        srv.settimeout(0.1)
        while not stop_flag.is_set():
            try:
                conn, _ = srv.accept()
                conn.close()
            except TimeoutError:
                continue
            except OSError:
                break

    thread = threading.Thread(target=_accept_loop, daemon=True)
    thread.start()

    try:
        scanner = PingScanner(samples_per_host=2, timeout_sec=0.4)
        targets = [
            PingTarget(id="bad", name="Closed Port", host="127.0.0.1", port=1, kind="socks5"),
            PingTarget(id="good", name="Local Loopback", host="127.0.0.1", port=port, kind="socks5"),
        ]
        results = scanner.scan_targets(targets)
        assert len(results) == 2
        assert results[0].target_id == "good"
        assert results[0].reachable
        assert results[0].avg_ms is not None
        assert results[0].avg_ms < 500.0
        assert results[1].target_id == "bad"
        assert not results[1].reachable
    finally:
        stop_flag.set()
        srv.close()
        thread.join(timeout=1.0)
