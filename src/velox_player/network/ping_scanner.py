"""Multi-server / VPN node latency, jitter, and packet-loss scanner."""

from __future__ import annotations

import os
import re
import socket
import statistics
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlparse


@dataclass
class PingTarget:
    """Represents a VPN node, proxy server, or streaming mirror endpoint."""

    id: str
    name: str
    host: str
    port: int | None = None
    kind: str = "stream"  # wireguard | openvpn | socks5 | http | stream


@dataclass
class PingResult:
    """Measured latency, jitter, packet loss, and ranking score for a target."""

    target_id: str
    name: str
    host: str
    port: int | None
    kind: str
    method: str
    avg_ms: float | None
    min_ms: float | None
    max_ms: float | None
    jitter_ms: float | None
    loss_pct: float
    samples_ms: list[float] = field(default_factory=list)
    quality: str = "Unreachable"
    error: str = ""

    @property
    def reachable(self) -> bool:
        return self.avg_ms is not None and self.loss_pct < 100.0

    @property
    def score(self) -> float:
        """Lower is better; unreachable nodes score infinity."""
        if not self.reachable or self.avg_ms is None:
            return float("inf")
        jitter = self.jitter_ms or 0.0
        return self.avg_ms + (jitter * 1.5) + (self.loss_pct * 25.0)


def classify_quality(avg_ms: float | None, loss_pct: float) -> str:
    """Classify streaming connection quality from latency and packet loss."""
    if avg_ms is None or loss_pct >= 100.0:
        return "Unreachable"
    if loss_pct >= 20.0 or avg_ms >= 180.0:
        return "Poor"
    if loss_pct >= 5.0 or avg_ms >= 100.0:
        return "Fair"
    if avg_ms >= 45.0:
        return "Good"
    return "Excellent"


def extract_host_port_from_url(url: str) -> tuple[str, int | None]:
    """Extract (host, port) from a stream URL or bare hostname."""
    text = url.strip()
    if not text:
        raise ValueError("Empty URL")
    if "://" not in text:
        text = f"http://{text}"
    parsed = urlparse(text)
    host = parsed.hostname
    if not host:
        raise ValueError(f"Could not extract host from URL: {url!r}")
    port = parsed.port
    if port is None:
        scheme_defaults = {
            "http": 80,
            "https": 443,
            "rtsp": 554,
            "rtmp": 1935,
            "socks5": 1080,
        }
        port = scheme_defaults.get(parsed.scheme.lower())
    return host, port


def tcp_probe(host: str, port: int, timeout: float = 2.0) -> float | None:
    """Measure TCP handshake RTT in milliseconds, or None on timeout/error."""
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return (time.perf_counter() - start) * 1000.0
    except OSError:
        return None


def parse_ping_output(output: str, sent_count: int) -> tuple[list[float], float]:
    """Parse Windows/POSIX `ping` stdout into (sample_rtts_ms, loss_pct)."""
    samples: list[float] = []
    # Matches Windows "time=23ms", "time<1ms" and POSIX "time=23.4 ms"
    for match in re.finditer(r"time([=<])\s*([\d.]+)\s*ms", output, re.IGNORECASE):
        op, val = match.group(1), float(match.group(2))
        samples.append(0.5 if op == "<" else val)

    loss_match = re.search(r"(\d+(?:\.\d+)?)%\s*(?:packet\s+)?loss", output, re.IGNORECASE)
    if loss_match:
        loss_pct = float(loss_match.group(1))
    elif sent_count > 0:
        received = min(len(samples), sent_count)
        loss_pct = ((sent_count - received) / sent_count) * 100.0
    else:
        loss_pct = 100.0

    return samples, loss_pct


def icmp_probe(host: str, count: int = 3, timeout_ms: int = 1200) -> tuple[list[float], float, str]:
    """Run system ICMP ping without requiring raw socket admin rights."""
    if os.name == "nt":
        cmd = ["ping", "-n", str(count), "-w", str(timeout_ms), host]
    else:
        timeout_sec = max(1, round(timeout_ms / 1000))
        cmd = ["ping", "-c", str(count), "-W", str(timeout_sec), host]

    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=max(4.0, (count * timeout_ms / 1000.0) + 2.5),
            creationflags=creation_flags,
        )
    except Exception as exc:
        return [], 100.0, str(exc)

    combined = f"{proc.stdout}\n{proc.stderr}"
    samples, loss_pct = parse_ping_output(combined, sent_count=count)
    err = "" if samples else (proc.stderr.strip() or "ICMP request timed out")
    return samples, loss_pct, err


def _compute_metrics(samples: list[float]) -> tuple[float | None, float | None, float | None, float | None]:
    if not samples:
        return None, None, None, None
    avg_ms = sum(samples) / len(samples)
    min_ms = min(samples)
    max_ms = max(samples)
    if len(samples) >= 2:
        diffs = [abs(samples[i] - samples[i - 1]) for i in range(1, len(samples))]
        jitter_ms = sum(diffs) / len(diffs)
    else:
        jitter_ms = 0.0 if len(samples) == 1 else statistics.pstdev(samples)
    return avg_ms, min_ms, max_ms, jitter_ms


class PingScanner:
    """Concurrent latency/jitter/loss scanner across VPN nodes and stream hosts."""

    def __init__(self, samples_per_host: int = 3, timeout_sec: float = 1.5) -> None:
        self.samples_per_host = max(1, samples_per_host)
        self.timeout_sec = timeout_sec

    def probe_target(self, target: PingTarget) -> PingResult:
        """Probe a single target using TCP handshake or ICMP fallback."""
        samples: list[float] = []
        loss_pct = 100.0
        method = "tcp"
        error = ""

        prefer_icmp = target.kind == "wireguard" or target.port is None
        allow_icmp_fallback = target.kind in ("wireguard", "openvpn")

        if not prefer_icmp and target.port is not None:
            for _ in range(self.samples_per_host):
                rtt = tcp_probe(target.host, target.port, timeout=self.timeout_sec)
                if rtt is not None:
                    samples.append(rtt)
            if samples:
                loss_pct = ((self.samples_per_host - len(samples)) / self.samples_per_host) * 100.0
                method = f"tcp:{target.port}"
            elif allow_icmp_fallback:
                # Fall back to ICMP for UDP-based VPN endpoints (e.g. OpenVPN UDP)
                icmp_samples, icmp_loss, icmp_err = icmp_probe(
                    target.host,
                    count=self.samples_per_host,
                    timeout_ms=int(self.timeout_sec * 1000),
                )
                if icmp_samples:
                    samples, loss_pct = icmp_samples, icmp_loss
                    method = "icmp"
                else:
                    error = icmp_err or f"TCP:{target.port} unreachable"
            else:
                error = f"TCP:{target.port} unreachable"
        else:
            icmp_samples, icmp_loss, icmp_err = icmp_probe(
                target.host,
                count=self.samples_per_host,
                timeout_ms=int(self.timeout_sec * 1000),
            )
            samples, loss_pct = icmp_samples, icmp_loss
            method = "icmp"
            if not samples:
                # Optional TCP 443 fallback when ICMP is blocked on a VPN/stream server
                fallback_port = 443
                tcp_samples = [
                    rtt
                    for _ in range(self.samples_per_host)
                    if (rtt := tcp_probe(target.host, fallback_port, timeout=self.timeout_sec)) is not None
                ]
                if tcp_samples:
                    samples = tcp_samples
                    loss_pct = ((self.samples_per_host - len(samples)) / self.samples_per_host) * 100.0
                    method = "tcp:443"
                else:
                    error = icmp_err

        avg_ms, min_ms, max_ms, jitter_ms = _compute_metrics(samples)
        quality = classify_quality(avg_ms, loss_pct)

        return PingResult(
            target_id=target.id,
            name=target.name,
            host=target.host,
            port=target.port,
            kind=target.kind,
            method=method,
            avg_ms=avg_ms,
            min_ms=min_ms,
            max_ms=max_ms,
            jitter_ms=jitter_ms,
            loss_pct=loss_pct,
            samples_ms=samples,
            quality=quality,
            error=error,
        )

    def scan_targets(
        self,
        targets: list[PingTarget],
        max_workers: int = 10,
        on_result: Callable[[PingResult], None] | None = None,
    ) -> list[PingResult]:
        """Scan multiple targets concurrently and return results sorted fastest-first."""
        if not targets:
            return []

        results: list[PingResult] = []
        workers = max(1, min(max_workers, len(targets)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            future_map = {pool.submit(self.probe_target, t): t for t in targets}
            for future in as_completed(future_map):
                res = future.result()
                results.append(res)
                if on_result is not None:
                    on_result(res)

        results.sort(key=lambda r: r.score)
        return results
