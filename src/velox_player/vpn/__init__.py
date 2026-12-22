"""VPN and app-level proxy profile management."""

from .manager import ConnectionState, VpnManager
from .profiles import (
    ProfileStore,
    VpnProfile,
    parse_openvpn_conf,
    parse_wireguard_conf,
)

__all__ = [
    "ConnectionState",
    "ProfileStore",
    "VpnManager",
    "VpnProfile",
    "parse_openvpn_conf",
    "parse_wireguard_conf",
]
