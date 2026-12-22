# Contributing to VeloxPlayer

Thank you for your interest in contributing to **VeloxPlayer**! Contributions, bug reports, and feature ideas are welcome.

## Development Setup

1. Clone or download the repository:
   ```bash
   git clone https://github.com/abhijithprathap01-afk/velox-player.git
   cd velox-player
   ```
2. Create a Python 3.10+ virtual environment and install dependencies:
   ```bash
   python -m venv .venv
   # Windows:
   .\.venv\Scripts\activate
   # Linux/macOS:
   # source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. Run the application:
   ```bash
   python run.py
   ```
4. Run the test suite:
   ```bash
   pytest -v
   ```

## Guidelines

- **Keep UI responsive**: Run network scans, VPN subprocesses, and stream URL resolution on background worker threads, never on the Qt main thread.
- **Preserve privacy**: Never commit `.conf`, `.ovpn`, proxy credentials, or personal `profiles.json` files.
- **Write tests**: Add or update `pytest` unit tests under `tests/` for parser, network scanner, or player engine changes.
- **Cross-platform mindset**: Guard Windows-specific APIs (`os.name == "nt"`, `ctypes.windll`) so imports and core features still work on Linux/macOS.

## Pull Request Checklist

- [ ] All tests pass (`pytest -v`)
- [ ] New functions/classes include concise docstrings
- [ ] No secrets, `.conf`/`.ovpn` files, or `.venv` artifacts are included
- [ ] `CHANGELOG.md` or `README.md` updated if user-facing behavior changed
