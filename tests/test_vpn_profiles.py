"""Tests for WireGuard/OpenVPN parsing, proxy URL generation, and ProfileStore."""

from pathlib import Path

import pytest

from velox_player.vpn.profiles import (
    ProfileStore,
    VpnProfile,
    parse_openvpn_conf,
    parse_wireguard_conf,
)


def test_parse_wireguard_conf_ipv4_and_region(tmp_path: Path) -> None:
    conf = tmp_path / "tokyo-wg.conf"
    conf.write_text(
        "# Region: JP-Tokyo\n"
        "[Interface]\n"
        "PrivateKey = fakekey==\n"
        "Address = 10.0.0.2/32\n"
        "[Peer]\n"
        "PublicKey = peerkey==\n"
        "AllowedIPs = 0.0.0.0/0\n"
        "Endpoint = 203.0.113.10:51820\n",
        encoding="utf-8",
    )
    prof = parse_wireguard_conf(conf)
    assert prof.name == "tokyo-wg"
    assert prof.kind == "wireguard"
    assert prof.host == "203.0.113.10"
    assert prof.port == 51820
    assert prof.region == "JP-Tokyo"
    assert not prof.is_proxy


def test_parse_wireguard_conf_ipv6_endpoint(tmp_path: Path) -> None:
    conf = tmp_path / "v6.conf"
    conf.write_text(
        "[Peer]\n"
        "Endpoint = [2001:db8::1]:51821\n",
        encoding="utf-8",
    )
    prof = parse_wireguard_conf(conf)
    assert prof.host == "2001:db8::1"
    assert prof.port == 51821
    assert prof.endpoint == "[2001:db8::1]:51821"


def test_parse_wireguard_conf_missing_endpoint_raises(tmp_path: Path) -> None:
    conf = tmp_path / "bad.conf"
    conf.write_text("[Interface]\nAddress = 10.0.0.2/32\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Endpoint"):
        parse_wireguard_conf(conf)


def test_parse_openvpn_conf(tmp_path: Path) -> None:
    ovpn = tmp_path / "sg-node.ovpn"
    ovpn.write_text(
        "client\n"
        "proto tcp\n"
        "remote vpn.example.net 443\n"
        "remote backup.example.net 1194\n",
        encoding="utf-8",
    )
    prof = parse_openvpn_conf(ovpn)
    assert prof.name == "sg-node"
    assert prof.kind == "openvpn"
    assert prof.host == "vpn.example.net"
    assert prof.port == 443
    assert "TCP" in prof.notes
    assert "+1 fallback" in prof.notes


def test_proxy_url_encoding() -> None:
    prof = VpnProfile(
        name="Local Socks",
        kind="socks5",
        host="127.0.0.1",
        port=1080,
        username="user@mail",
        password="p@ss:word",
    )
    assert prof.is_proxy
    assert prof.to_proxy_url() == "socks5://user%40mail:p%40ss%3Aword@127.0.0.1:1080"
    assert prof.to_proxy_url(include_auth=False) == "socks5://127.0.0.1:1080"


def test_profile_store_roundtrip(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path / "profiles.json")
    assert store.load() == []

    p1 = VpnProfile(name="Proxy 1", kind="http", host="127.0.0.1", port=8080, last_ping_ms=14.2)
    store.save([p1])
    loaded = store.load()
    assert len(loaded) == 1
    assert loaded[0].name == "Proxy 1"
    assert loaded[0].last_ping_ms == 14.2
