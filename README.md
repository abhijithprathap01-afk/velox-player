# VeloxPlayer

[![CI](https://github.com/abhijithprathap01-afk/velox-player/actions/workflows/ci.yml/badge.svg)](https://github.com/abhijithprathap01-afk/velox-player/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-orange.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![GUI: PySide6](https://img.shields.io/badge/UI-PySide6-41cd52.svg)](https://doc.qt.io/qtforpython-6/)
[![Engine: libVLC](https://img.shields.io/badge/Engine-libVLC-ff7a1a.svg)](https://www.videolan.org/vlc/libvlc.html)

**VeloxPlayer** is an open-source, VLC-powered desktop media player built with **PySide6 + libVLC**, featuring a **built-in VPN / App-Level Proxy Manager** and a **Multi-Server Ping Detector** to pick the fastest route before streaming.

---

## Key Features

- **VLC Media Engine (`libVLC`) + Automatic Fallback**
  - Plays local media and network streams (`.mp4`, `.mkv`, `.webm`, `.m3u8` HLS, `rtsp://`, `rtmp://`).
  - Supports audio & subtitle track switching, playback speed (`0.5x–2.0x`), video snapshots, drag-and-drop playlists, and live bitrate / dropped-frame telemetry.
  - Automatically falls back to `PySide6.QtMultimedia` if VLC Desktop (`libvlc.dll`) isn't installed yet.
  - Optional web stream resolution via `yt-dlp` when installed.
- **Built-in VPN & App-Level Proxy Manager**
  - **Import WireGuard (`.conf`)** and **OpenVPN (`.ovpn`)** profiles with automatic endpoint extraction (`host:port`, region tags, fallback remotes).
  - **App-Level SOCKS5 & HTTP Proxies**: Route only VeloxPlayer's stream traffic (via `libVLC` `--socks` / `--http-proxy`) with **no Administrator privileges required**.
  - Launch WireGuard service tunnels or OpenVPN subprocesses with live connection logs.
- **Multi-Server Ping Detector for Streaming**
  - Concurrently scans all configured VPN nodes, proxy servers, and custom stream mirrors for **average ping (`ms`)**, **jitter (`ms`)**, and **packet loss (`%`)**.
  - Smart **TCP handshake + ICMP fallback** probing (accurate for both TCP proxy ports and UDP VPN endpoints).
  - **Fastest & Connect** ranks nodes by latency/jitter/loss and connects to the best route in one click — or automatically before starting a network stream.
  - Live active stream host ping monitor in the top bar and diagnostics card.

---

## Project Structure

```text
velox-player/
├── .github/
│   ├── ISSUE_TEMPLATE/
│   ├── PULL_REQUEST_TEMPLATE.md
│   └── workflows/ci.yml
├── src/velox_player/
│   ├── app.py                  # Qt application entry point
│   ├── network/
│   │   └── ping_scanner.py     # Concurrent TCP/ICMP latency, jitter & loss scanner
│   ├── player/
│   │   ├── engine.py           # libVLC primary backend + QtMultimedia fallback
│   │   └── playlist.py         # Playlist item & JSON persistence
│   ├── ui/
│   │   ├── main_window.py      # VLC-style main window, transport bar & workers
│   │   ├── vpn_panel.py        # VPN (.conf/.ovpn) & SOCKS5/HTTP proxy manager UI
│   │   ├── ping_panel.py       # Multi-server Ping Scanner & telemetry UI
│   │   ├── dialogs.py          # Proxy, Ping Target, and Stream URL dialogs
│   │   └── theme.py            # Dark stylesheet
│   └── vpn/
│       ├── profiles.py         # WireGuard/OpenVPN parsers & ProfileStore
│       └── manager.py          # Proxy verification, WireGuard & OpenVPN controller
├── tests/                      # Pytest unit & headless UI smoke tests
├── CHANGELOG.md
├── CODE_OF_CONDUCT.md
├── CONTRIBUTING.md
├── LICENSE
├── SECURITY.md
├── pyproject.toml
├── requirements.txt
└── run.py
```

---

## Quick Start

### 1. Clone and install dependencies

```powershell
git clone https://github.com/abhijithprathap01-afk/velox-player.git
cd velox-player
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

*(On Linux/macOS, activate with `source .venv/bin/activate`.)*

### 2. Run VeloxPlayer

```powershell
python run.py
```

### 3. Recommended Optional Runtimes (Windows)

- **Full VLC codecs, snapshots & per-app `libVLC` proxy routing**:
  ```powershell
  winget install VideoLAN.VLC
  ```
- **System-wide WireGuard / OpenVPN tunnels** *(optional — app-level SOCKS5/HTTP proxies work without installing these or running as Admin)*:
  ```powershell
  winget install WireGuard.WireGuard
  winget install OpenVPNTechnologies.OpenVPN
  ```

---

## Keyboard Shortcuts

| Shortcut | Action |
| --- | --- |
| `Space` | Play / Pause |
| `F` | Toggle Fullscreen |
| `Esc` | Exit Fullscreen |
| `M` | Mute / Unmute |
| `Left` / `Right` | Seek `-5s` / `+5s` |
| `Up` / `Down` | Volume `+5%` / `-5%` |

---

## Running Tests

```powershell
pytest -v
```

For headless environments (CI / Linux without display):

```bash
QT_QPA_PLATFORM=offscreen pytest -v
```

---

## Contributing & Security

- Please read [CONTRIBUTING.md](CONTRIBUTING.md) and our [Code of Conduct](CODE_OF_CONDUCT.md) before opening a pull request.
- To report a security vulnerability, see [SECURITY.md](SECURITY.md).

## License

Released under the [MIT License](LICENSE).
