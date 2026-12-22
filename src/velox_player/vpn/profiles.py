"""VPN & Proxy profile models, config parsers (.conf / .ovpn), and JSON persistence."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import quote

ProfileKind = Literal["wireguard", "openvpn", "socks5", "http"]

DEFAULT_CONFIG_DIR = Path.home() / ".velox_player"
DEFAULT_PROFILES_PATH = DEFAULT_CONFIG_DIR / "profiles.json"


@dataclass
class VpnProfile:
    """Represents a WireGuard, OpenVPN, SOCKS5, or HTTP proxy node."""

    name: str
    kind: ProfileKind
    host: str
    port: int
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    username: str = ""
    password: str = ""
    config_path: str = ""
    region: str = ""
    notes: str = ""
    last_ping_ms: float | None = None
    last_jitter_ms: float | None = None
    last_loss_pct: float | None = None

    @property
    def is_proxy(self) -> bool:
        """Return True if this profile is an app-level proxy (no admin rights needed)."""
        return self.kind in ("socks5", "http")

    @property
    def endpoint(self) -> str:
        """Formatted host:port string (brackets IPv6 addresses)."""
        if ":" in self.host and not self.host.startswith("["):
            return f"[{self.host}]:{self.port}"
        return f"{self.host}:{self.port}"

    def to_proxy_url(self, include_auth: bool = True) -> str:
        """Build a proxy URL for libVLC / yt-dlp / HTTP clients."""
        if not self.is_proxy:
            raise ValueError(f"Profile kind '{self.kind}' is not a proxy.")
        scheme = "socks5" if self.kind == "socks5" else "http"
        auth = ""
        if include_auth and self.username:
            user = quote(self.username, safe="")
            pwd = quote(self.password, safe="")
            auth = f"{user}:{pwd}@" if self.password else f"{user}@"
        return f"{scheme}://{auth}{self.endpoint}"


def _split_host_port(endpoint: str, default_port: int) -> tuple[str, int]:
    """Parse 'host:port' or '[ipv6]:port' into (host, port)."""
    value = endpoint.strip()
    if not value:
        raise ValueError("Empty endpoint")

    if value.startswith("["):
        match = re.match(r"^\[([^\]]+)\](?::(\d+))?$", value)
        if not match:
            raise ValueError(f"Invalid IPv6 endpoint: {endpoint!r}")
        host = match.group(1)
        port = int(match.group(2)) if match.group(2) else default_port
        return host, port

    if value.count(":") == 1:
        host, port_str = value.split(":", 1)
        return host.strip(), int(port_str.strip())

    return value, default_port


def parse_wireguard_conf(path: str | Path, name: str | None = None) -> VpnProfile:
    """Parse a WireGuard .conf file and extract its peer endpoint metadata."""
    conf_path = Path(path)
    if not conf_path.is_file():
        raise FileNotFoundError(f"WireGuard config not found: {conf_path}")

    text = conf_path.read_text(encoding="utf-8", errors="replace")
    section = ""
    endpoint_raw = ""
    region = ""
    allowed_ips = ""

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            comment = line.lstrip("#").strip()
            if comment.lower().startswith("region:"):
                region = comment.split(":", 1)[1].strip()
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if "=" not in line:
            continue
        key, val = [part.strip() for part in line.split("=", 1)]
        key_lower = key.lower()
        if section == "peer":
            if key_lower == "endpoint" and not endpoint_raw:
                endpoint_raw = val
            elif key_lower == "allowedips" and not allowed_ips:
                allowed_ips = val

    if not endpoint_raw:
        raise ValueError(f"No [Peer] Endpoint found in WireGuard config: {conf_path.name}")

    host, port = _split_host_port(endpoint_raw, default_port=51820)
    profile_name = name or conf_path.stem
    notes = f"AllowedIPs: {allowed_ips}" if allowed_ips else "WireGuard tunnel"

    return VpnProfile(
        name=profile_name,
        kind="wireguard",
        host=host,
        port=port,
        config_path=str(conf_path.resolve()),
        region=region,
        notes=notes,
    )


def parse_openvpn_conf(path: str | Path, name: str | None = None) -> VpnProfile:
    """Parse an OpenVPN .ovpn file and extract its remote server host and port."""
    conf_path = Path(path)
    if not conf_path.is_file():
        raise FileNotFoundError(f"OpenVPN config not found: {conf_path}")

    text = conf_path.read_text(encoding="utf-8", errors="replace")
    remotes: list[tuple[str, int, str]] = []
    default_proto = "udp"

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        # Strip inline comments
        line = re.split(r"\s+[#;]", line, maxsplit=1)[0].strip()
        tokens = line.split()
        if not tokens:
            continue
        directive = tokens[0].lower()
        if directive == "proto" and len(tokens) >= 2:
            default_proto = tokens[1].lower()
        elif directive == "remote" and len(tokens) >= 2:
            host = tokens[1]
            port = int(tokens[2]) if len(tokens) >= 3 and tokens[2].isdigit() else 1194
            proto = tokens[3].lower() if len(tokens) >= 4 else default_proto
            remotes.append((host, port, proto))

    if not remotes:
        raise ValueError(f"No 'remote' directive found in OpenVPN config: {conf_path.name}")

    host, port, proto = remotes[0]
    extra = f" (+{len(remotes) - 1} fallback)" if len(remotes) > 1 else ""
    return VpnProfile(
        name=name or conf_path.stem,
        kind="openvpn",
        host=host,
        port=port,
        config_path=str(conf_path.resolve()),
        notes=f"OpenVPN ({proto.upper()}){extra}",
    )


class ProfileStore:
    """Persists VPN and proxy profiles in a local JSON file."""

    def __init__(self, path: str | Path = DEFAULT_PROFILES_PATH) -> None:
        self.path = Path(path)

    def load(self) -> list[VpnProfile]:
        """Load saved profiles from disk; returns empty list if file does not exist."""
        if not self.path.exists():
            return []
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        items = raw.get("profiles", []) if isinstance(raw, dict) else raw
        profiles: list[VpnProfile] = []
        for item in items:
            try:
                profiles.append(VpnProfile(**item))
            except TypeError:
                continue
        return profiles

    def save(self, profiles: list[VpnProfile]) -> None:
        """Write profiles to disk safely."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "profiles": [asdict(p) for p in profiles]}
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
