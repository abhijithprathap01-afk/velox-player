# Changelog

All notable changes to **VeloxPlayer** will be documented in this file.

## [0.1.0] - 2026-12-22

### Added
- **VLC-Powered Media Engine**: Native `libVLC` playback (`python-vlc`) with automatic `QtMultimedia` fallback when `libvlc.dll` is not present.
- **Stream & Local Playback Controls**: Drag-and-drop files/URLs, playlist queue persistence, seek bar, volume/mute, playback speed (`0.5x–2.0x`), audio/subtitle track selection, snapshots, and fullscreen shortcuts.
- **Built-in VPN & Proxy Manager**:
  - WireGuard (`.conf`) and OpenVPN (`.ovpn`) profile parser and tunnel launcher.
  - App-level SOCKS5 and HTTP proxy routing for `libVLC` streams without requiring Administrator privileges.
- **Multi-Server Ping Scanner**:
  - Concurrent TCP handshake + ICMP latency, jitter, and packet-loss probing across VPN nodes, proxies, and stream targets.
  - **Fastest & Connect** automatic route selection and live active stream host ping telemetry.

[0.1.0]: https://github.com/abhijithprathap01-afk/velox-player/releases/tag/v0.1.0
