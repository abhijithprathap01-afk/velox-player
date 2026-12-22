# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 0.1.x   | :white_check_mark: |

## Security Considerations in VeloxPlayer

- **Local Profile Storage**: VPN and proxy profiles are stored locally in `~/.velox_player/profiles.json`. Avoid sharing this file if it contains proxy usernames or passwords.
- **No Built-in Telemetry**: VeloxPlayer does not phone home or transmit your VPN configs, proxy credentials, or playback history to any third party.
- **System Tunnel Privileges**: WireGuard and OpenVPN system-wide tunnels execute local `wireguard.exe` / `openvpn.exe` binaries using explicit argument arrays (no shell interpolation). App-level SOCKS5/HTTP proxy routing operates strictly within `libVLC` / `yt-dlp` without elevated privileges.

## Reporting a Vulnerability

If you discover a security issue (such as credential leakage, unsafe command execution, or parser vulnerabilities in `.conf`/`.ovpn` handling):

1. **Do not** open a public issue with exploit details.
2. Use GitHub's **Private Vulnerability Reporting** ([Report a vulnerability](https://github.com/abhijithprathap01-afk/velox-player/security/advisories/new)) on the repository, or contact the maintainer directly.
3. Include steps to reproduce, affected version, and potential impact. We will acknowledge reports promptly and release a fix as soon as verified.
