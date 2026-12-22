"""Dialogs for adding proxy/VPN profiles, custom ping targets, and opening streams."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from velox_player.network.ping_scanner import PingTarget
from velox_player.vpn.profiles import VpnProfile


class AddProxyDialog(QDialog):
    """Create a SOCKS5 or HTTP app-level proxy profile."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add App-Level Proxy Profile")
        self.setMinimumWidth(400)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g., Tokyo SOCKS5 Node")
        self.kind_combo = QComboBox()
        self.kind_combo.addItems(["socks5", "http"])
        self.host_edit = QLineEdit()
        self.host_edit.setPlaceholderText("127.0.0.1 or proxy.example.com")
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(1080)
        self.region_edit = QLineEdit()
        self.region_edit.setPlaceholderText("Optional (e.g., SG, US-West)")
        self.user_edit = QLineEdit()
        self.user_edit.setPlaceholderText("Optional")
        self.pass_edit = QLineEdit()
        self.pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pass_edit.setPlaceholderText("Optional")

        self.kind_combo.currentTextChanged.connect(self._on_kind_changed)

        form.addRow("Profile Name:", self.name_edit)
        form.addRow("Protocol:", self.kind_combo)
        form.addRow("Host / IP:", self.host_edit)
        form.addRow("Port:", self.port_spin)
        form.addRow("Region Tag:", self.region_edit)
        form.addRow("Username:", self.user_edit)
        form.addRow("Password:", self.pass_edit)
        layout.addLayout(form)

        info = QLabel(
            "App-level proxies route only VeloxPlayer's media traffic and do not require Administrator privileges."
        )
        info.setObjectName("Muted")
        info.setWordWrap(True)
        layout.addWidget(info)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_kind_changed(self, kind: str) -> None:
        if kind == "http" and self.port_spin.value() == 1080:
            self.port_spin.setValue(8080)
        elif kind == "socks5" and self.port_spin.value() == 8080:
            self.port_spin.setValue(1080)

    def build_profile(self) -> VpnProfile | None:
        host = self.host_edit.text().strip()
        if not host:
            return None
        name = self.name_edit.text().strip() or f"{self.kind_combo.currentText().upper()} ({host})"
        return VpnProfile(
            name=name,
            kind=self.kind_combo.currentText(),  # type: ignore[arg-type]
            host=host,
            port=self.port_spin.value(),
            region=self.region_edit.text().strip(),
            username=self.user_edit.text().strip(),
            password=self.pass_edit.text(),
            notes="App-level proxy",
        )


class AddPingTargetDialog(QDialog):
    """Add a custom stream server or mirror endpoint to the Ping Scanner."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Add Stream / Server Ping Target")
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g., CDN Mirror EU")
        self.host_edit = QLineEdit()
        self.host_edit.setPlaceholderText("stream.example.com or 1.1.1.1")
        self.port_spin = QSpinBox()
        self.port_spin.setRange(0, 65535)
        self.port_spin.setValue(443)
        self.port_spin.setSpecialValueText("ICMP Only")

        form.addRow("Label:", self.name_edit)
        form.addRow("Host / IP:", self.host_edit)
        form.addRow("TCP Port (0 = ICMP):", self.port_spin)
        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def build_target(self) -> PingTarget | None:
        host = self.host_edit.text().strip()
        if not host:
            return None
        name = self.name_edit.text().strip() or host
        port = self.port_spin.value() or None
        return PingTarget(
            id=f"custom:{host}:{port or 0}",
            name=name,
            host=host,
            port=port,
            kind="stream",
        )


class OpenStreamDialog(QDialog):
    """Dialog for opening a network stream URL with optional yt-dlp and fastest-VPN routing."""

    SAMPLE_STREAMS = [
        ("Big Buck Bunny (MP4)", "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/BigBuckBunny.mp4"),
        ("Mux Test HLS (.m3u8)", "https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8"),
    ]

    def __init__(self, parent=None, auto_pick_default: bool = False) -> None:
        super().__init__(parent)
        self.setWindowTitle("Open Network Stream")
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("https://..., rtsp://..., rtmp://..., or .m3u8")
        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Optional display title")

        form.addRow("Stream URL:", self.url_edit)
        form.addRow("Title:", self.title_edit)
        layout.addLayout(form)

        presets_row = QHBoxLayout()
        presets_label = QLabel("Quick Test Streams:")
        presets_label.setObjectName("Muted")
        presets_row.addWidget(presets_label)
        for label, url in self.SAMPLE_STREAMS:
            btn = QPushButton(label)
            btn.clicked.connect(lambda _checked=False, u=url, t=label: self._fill_sample(u, t))
            presets_row.addWidget(btn)
        presets_row.addStretch()
        layout.addLayout(presets_row)

        self.resolve_ytdlp_chk = QCheckBox("Resolve webpage URLs using yt-dlp (when available)")
        self.resolve_ytdlp_chk.setChecked(True)
        self.pick_fastest_chk = QCheckBox(
            "Scan VPN/Proxy nodes and connect to fastest before playing"
        )
        self.pick_fastest_chk.setChecked(auto_pick_default)

        layout.addWidget(self.resolve_ytdlp_chk)
        layout.addWidget(self.pick_fastest_chk)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _fill_sample(self, url: str, title: str) -> None:
        self.url_edit.setText(url)
        self.title_edit.setText(title)
