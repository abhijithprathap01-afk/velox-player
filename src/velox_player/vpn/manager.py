"""VPN & App-Level Proxy connection manager for Windows and POSIX."""

from __future__ import annotations

import ctypes
import os
import shutil
import socket
import subprocess
import threading
import time
from enum import Enum
from pathlib import Path
from typing import Callable

from .profiles import VpnProfile


class ConnectionState(str, Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    ERROR = "error"


def is_windows_admin() -> bool:
    """Return True if the current process has Administrator privileges on Windows."""
    if os.name != "nt":
        return os.geteuid() == 0 if hasattr(os, "geteuid") else False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def find_wireguard_exe() -> str | None:
    """Locate wireguard.exe on Windows."""
    candidates = [
        shutil.which("wireguard"),
        r"C:\Program Files\WireGuard\wireguard.exe",
        r"C:\Program Files (x86)\WireGuard\wireguard.exe",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(candidate)
    return None


def find_openvpn_exe() -> str | None:
    """Locate openvpn.exe (or openvpn on POSIX)."""
    candidates = [
        shutil.which("openvpn"),
        r"C:\Program Files\OpenVPN\bin\openvpn.exe",
        r"C:\Program Files (x86)\OpenVPN\bin\openvpn.exe",
        r"C:\Program Files\OpenVPN Connect\openvpn.exe",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(candidate)
    return None


class VpnManager:
    """Coordinates WireGuard tunnels, OpenVPN subprocesses, and app-level proxies."""

    def __init__(self) -> None:
        self.state: ConnectionState = ConnectionState.DISCONNECTED
        self.active_profile: VpnProfile | None = None
        self.status_message: str = "Not connected"
        self.logs: list[str] = []
        self._openvpn_proc: subprocess.Popen[str] | None = None
        self._wireguard_tunnel_name: str | None = None
        self._listeners: list[Callable[[ConnectionState, VpnProfile | None, str], None]] = []
        self._lock = threading.Lock()

    def add_listener(
        self, callback: Callable[[ConnectionState, VpnProfile | None, str], None]
    ) -> None:
        self._listeners.append(callback)

    def _emit(self) -> None:
        for cb in list(self._listeners):
            try:
                cb(self.state, self.active_profile, self.status_message)
            except Exception:
                pass

    def _log(self, msg: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        self.logs.append(f"[{timestamp}] {msg}")
        if len(self.logs) > 300:
            self.logs = self.logs[-300:]

    @property
    def active_proxy_profile(self) -> VpnProfile | None:
        """Return the active profile if app-level proxy routing is currently active."""
        if (
            self.state == ConnectionState.CONNECTED
            and self.active_profile is not None
            and self.active_profile.is_proxy
        ):
            return self.active_profile
        return None

    def capabilities(self) -> dict[str, bool | str | None]:
        """Inspect local system binaries and admin privileges."""
        wg = find_wireguard_exe()
        ovpn = find_openvpn_exe()
        return {
            "wireguard_installed": wg is not None,
            "wireguard_path": wg,
            "openvpn_installed": ovpn is not None,
            "openvpn_path": ovpn,
            "is_admin": is_windows_admin(),
            "app_proxy_ready": True,
        }

    def connect(self, profile: VpnProfile) -> tuple[bool, str]:
        """Connect to a proxy or VPN profile asynchronously or synchronously."""
        self.disconnect(quiet=True)

        with self._lock:
            self.state = ConnectionState.CONNECTING
            self.active_profile = profile
            self.status_message = f"Connecting to {profile.name}..."
        self._log(f"Connecting ({profile.kind.upper()}) -> {profile.endpoint}")
        self._emit()

        if profile.is_proxy:
            return self._connect_proxy(profile)
        if profile.kind == "wireguard":
            return self._connect_wireguard(profile)
        if profile.kind == "openvpn":
            return self._connect_openvpn(profile)

        return self._fail(f"Unsupported profile kind: {profile.kind}")

    def _fail(self, message: str) -> tuple[bool, str]:
        with self._lock:
            self.state = ConnectionState.ERROR
            self.status_message = message
        self._log(f"ERROR: {message}")
        self._emit()
        return False, message

    def _connect_proxy(self, profile: VpnProfile) -> tuple[bool, str]:
        """Verify TCP reachability to the SOCKS5/HTTP proxy and enable player routing."""
        start = time.perf_counter()
        try:
            with socket.create_connection((profile.host, profile.port), timeout=4.0):
                rtt_ms = (time.perf_counter() - start) * 1000.0
        except OSError as exc:
            return self._fail(
                f"Cannot reach proxy {profile.endpoint} ({exc}). Check host/port or local proxy client."
            )

        with self._lock:
            self.state = ConnectionState.CONNECTED
            self.active_profile = profile
            self.status_message = (
                f"Proxy active: {profile.name} ({profile.kind.upper()} • {rtt_ms:.0f} ms)"
            )
        self._log(
            f"App-level {profile.kind.upper()} proxy active at {profile.endpoint} ({rtt_ms:.1f} ms)."
        )
        self._emit()
        return True, self.status_message

    def _connect_wireguard(self, profile: VpnProfile) -> tuple[bool, str]:
        wg_exe = find_wireguard_exe()
        if not wg_exe:
            return self._fail(
                "WireGuard is not installed. Install WireGuard (winget install WireGuard.WireGuard) "
                "or use an App-Level SOCKS5/HTTP proxy profile."
            )
        if not profile.config_path or not Path(profile.config_path).is_file():
            return self._fail("WireGuard .conf file path is missing or does not exist.")
        if os.name == "nt" and not is_windows_admin():
            return self._fail(
                "WireGuard system tunnels require Administrator privileges on Windows. "
                "Run VeloxPlayer as Administrator, or use an App-Level SOCKS5/HTTP proxy profile."
            )

        conf_path = Path(profile.config_path)
        try:
            proc = subprocess.run(
                [wg_exe, "/installtunnelservice", str(conf_path)],
                capture_output=True,
                text=True,
                timeout=15,
            )
        except Exception as exc:
            return self._fail(f"Failed to start WireGuard tunnel: {exc}")

        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()
            return self._fail(f"WireGuard failed: {detail}")

        self._wireguard_tunnel_name = conf_path.stem
        with self._lock:
            self.state = ConnectionState.CONNECTED
            self.status_message = f"WireGuard tunnel active: {profile.name}"
        self._log(f"WireGuard service '{self._wireguard_tunnel_name}' installed and started.")
        self._emit()
        return True, self.status_message

    def _connect_openvpn(self, profile: VpnProfile) -> tuple[bool, str]:
        ovpn_exe = find_openvpn_exe()
        if not ovpn_exe:
            return self._fail(
                "OpenVPN is not installed. Install OpenVPN (winget install OpenVPNTechnologies.OpenVPN) "
                "or use an App-Level SOCKS5/HTTP proxy profile."
            )
        if not profile.config_path or not Path(profile.config_path).is_file():
            return self._fail("OpenVPN .ovpn file path is missing or does not exist.")
        if os.name == "nt" and not is_windows_admin():
            return self._fail(
                "OpenVPN TAP/Wintun tunnels require Administrator privileges on Windows. "
                "Run VeloxPlayer as Administrator, or use an App-Level SOCKS5/HTTP proxy profile."
            )

        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.Popen(
                [ovpn_exe, "--config", profile.config_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=creation_flags,
            )
        except Exception as exc:
            return self._fail(f"Failed to launch OpenVPN: {exc}")

        self._openvpn_proc = proc
        threading.Thread(
            target=self._watch_openvpn,
            args=(proc, profile),
            daemon=True,
        ).start()
        return True, f"Starting OpenVPN ({profile.name})..."

    def _watch_openvpn(self, proc: subprocess.Popen[str], profile: VpnProfile) -> None:
        if proc.stdout is None:
            return
        for line in proc.stdout:
            text = line.strip()
            if not text:
                continue
            self._log(f"OVPN: {text}")
            if "Initialization Sequence Completed" in text:
                with self._lock:
                    if self._openvpn_proc is proc:
                        self.state = ConnectionState.CONNECTED
                        self.status_message = f"OpenVPN active: {profile.name}"
                self._emit()
        code = proc.poll()
        with self._lock:
            if self._openvpn_proc is proc:
                self._openvpn_proc = None
                if self.state != ConnectionState.DISCONNECTED:
                    self.state = ConnectionState.ERROR if code not in (0, None) else ConnectionState.DISCONNECTED
                    self.status_message = (
                        f"OpenVPN exited (code {code})"
                        if code not in (0, None)
                        else "Disconnected"
                    )
                    self.active_profile = None
                self._emit()

    def disconnect(self, quiet: bool = False) -> None:
        """Tear down any active proxy, WireGuard tunnel, or OpenVPN process."""
        if self._openvpn_proc is not None:
            try:
                self._openvpn_proc.terminate()
                self._openvpn_proc.wait(timeout=3)
            except Exception:
                try:
                    self._openvpn_proc.kill()
                except Exception:
                    pass
            self._openvpn_proc = None

        if self._wireguard_tunnel_name:
            wg_exe = find_wireguard_exe()
            if wg_exe:
                try:
                    subprocess.run(
                        [wg_exe, "/uninstalltunnelservice", self._wireguard_tunnel_name],
                        capture_output=True,
                        text=True,
                        timeout=10,
                    )
                except Exception:
                    pass
            self._wireguard_tunnel_name = None

        with self._lock:
            self.state = ConnectionState.DISCONNECTED
            self.active_profile = None
            self.status_message = "Disconnected"

        if not quiet:
            self._log("Disconnected.")
            self._emit()
