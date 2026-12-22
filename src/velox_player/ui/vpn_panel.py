"""Built-in VPN (.conf / .ovpn) & App-Level Proxy manager panel."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from velox_player.vpn.manager import ConnectionState, VpnManager
from velox_player.vpn.profiles import (
    ProfileStore,
    VpnProfile,
    parse_openvpn_conf,
    parse_wireguard_conf,
)

from .dialogs import AddProxyDialog


class VpnPanel(QWidget):
    """Dock panel for importing, managing, and connecting VPN & Proxy profiles."""

    profiles_changed = Signal()
    connect_requested = Signal(object)  # emits VpnProfile
    disconnect_requested = Signal()

    def __init__(self, manager: VpnManager, store: ProfileStore, parent=None) -> None:
        super().__init__(parent)
        self.manager = manager
        self.store = store
        self.profiles: list[VpnProfile] = self.store.load()
        self._build_ui()
        self.refresh_table()
        self.refresh_status()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # Status Card
        status_card = QFrame()
        status_card.setObjectName("Card")
        sc_layout = QVBoxLayout(status_card)
        sc_layout.setContentsMargins(10, 8, 10, 8)
        sc_layout.setSpacing(4)

        self.status_title = QLabel("VPN / Proxy: Disconnected")
        self.status_title.setStyleSheet("font-weight: 700; font-size: 13px;")
        self.caps_label = QLabel("")
        self.caps_label.setObjectName("Muted")
        self.caps_label.setWordWrap(True)
        sc_layout.addWidget(self.status_title)
        sc_layout.addWidget(self.caps_label)
        layout.addWidget(status_card)

        # Import / Add Actions
        import_row = QHBoxLayout()
        self.btn_import_wg = QPushButton("+ WireGuard .conf")
        self.btn_import_ovpn = QPushButton("+ OpenVPN .ovpn")
        self.btn_add_proxy = QPushButton("+ Proxy (SOCKS5/HTTP)")
        self.btn_import_wg.clicked.connect(self._import_wireguard)
        self.btn_import_ovpn.clicked.connect(self._import_openvpn)
        self.btn_add_proxy.clicked.connect(self._add_proxy)
        import_row.addWidget(self.btn_import_wg)
        import_row.addWidget(self.btn_import_ovpn)
        import_row.addWidget(self.btn_add_proxy)
        layout.addLayout(import_row)

        # Profiles Table
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Profile", "Type", "Endpoint", "Ping"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemDoubleClicked.connect(lambda _item: self._connect_selected())
        layout.addWidget(self.table, stretch=1)

        # Connect / Disconnect / Remove
        action_row = QHBoxLayout()
        self.btn_connect = QPushButton("Connect Selected")
        self.btn_connect.setObjectName("SuccessBtn")
        self.btn_disconnect = QPushButton("Disconnect")
        self.btn_remove = QPushButton("Remove")
        self.btn_remove.setObjectName("DangerBtn")

        self.btn_connect.clicked.connect(self._connect_selected)
        self.btn_disconnect.clicked.connect(self.disconnect_requested.emit)
        self.btn_remove.clicked.connect(self._remove_selected)

        action_row.addWidget(self.btn_connect)
        action_row.addWidget(self.btn_disconnect)
        action_row.addWidget(self.btn_remove)
        layout.addLayout(action_row)

        # Log viewer
        log_lbl = QLabel("Connection Log")
        log_lbl.setObjectName("Muted")
        layout.addWidget(log_lbl)
        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumHeight(110)
        layout.addWidget(self.log_box)

    def refresh_status(self) -> None:
        caps = self.manager.capabilities()
        wg_txt = "WG: Ready" if caps["wireguard_installed"] else "WG: Not Installed"
        ovpn_txt = "OVPN: Ready" if caps["openvpn_installed"] else "OVPN: Not Installed"
        adm_txt = "Admin: Yes" if caps["is_admin"] else "Admin: No (App-Proxy works without admin)"
        self.caps_label.setText(f"{wg_txt}  •  {ovpn_txt}  •  {adm_txt}")

        state = self.manager.state
        if state == ConnectionState.CONNECTED:
            self.status_title.setStyleSheet("font-weight: 700; font-size: 13px; color: #56d364;")
        elif state == ConnectionState.CONNECTING:
            self.status_title.setStyleSheet("font-weight: 700; font-size: 13px; color: #f0b429;")
        elif state == ConnectionState.ERROR:
            self.status_title.setStyleSheet("font-weight: 700; font-size: 13px; color: #f85149;")
        else:
            self.status_title.setStyleSheet("font-weight: 700; font-size: 13px; color: #e6edf3;")
        self.status_title.setText(self.manager.status_message)
        self.log_box.setPlainText("\n".join(self.manager.logs[-40:]))
        self.log_box.verticalScrollBar().setValue(self.log_box.verticalScrollBar().maximum())

    def refresh_table(self) -> None:
        self.table.setRowCount(len(self.profiles))
        active_id = self.manager.active_profile.id if self.manager.active_profile else None

        for row, prof in enumerate(self.profiles):
            label = f"● {prof.name}" if prof.id == active_id else prof.name
            if prof.region:
                label = f"{label} [{prof.region}]"
            name_item = QTableWidgetItem(label)
            if prof.id == active_id:
                name_item.setForeground(QColor("#56d364"))

            kind_item = QTableWidgetItem(prof.kind.upper())
            endpoint_item = QTableWidgetItem(prof.endpoint)
            ping_str = f"{prof.last_ping_ms:.0f} ms" if prof.last_ping_ms is not None else "—"
            ping_item = QTableWidgetItem(ping_str)
            ping_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            self.table.setItem(row, 0, name_item)
            self.table.setItem(row, 1, kind_item)
            self.table.setItem(row, 2, endpoint_item)
            self.table.setItem(row, 3, ping_item)

    def _selected_profile(self) -> VpnProfile | None:
        row = self.table.currentRow()
        if 0 <= row < len(self.profiles):
            return self.profiles[row]
        return None

    def _import_wireguard(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Import WireGuard Config", "", "WireGuard Config (*.conf);;All Files (*.*)"
        )
        added = 0
        for path in paths:
            try:
                profile = parse_wireguard_conf(path)
                self.profiles.append(profile)
                added += 1
            except Exception as exc:
                QMessageBox.warning(self, "WireGuard Import Failed", str(exc))
        if added:
            self.store.save(self.profiles)
            self.refresh_table()
            self.profiles_changed.emit()

    def _import_openvpn(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Import OpenVPN Config", "", "OpenVPN Config (*.ovpn *.conf);;All Files (*.*)"
        )
        added = 0
        for path in paths:
            try:
                profile = parse_openvpn_conf(path)
                self.profiles.append(profile)
                added += 1
            except Exception as exc:
                QMessageBox.warning(self, "OpenVPN Import Failed", str(exc))
        if added:
            self.store.save(self.profiles)
            self.refresh_table()
            self.profiles_changed.emit()

    def _add_proxy(self) -> None:
        dlg = AddProxyDialog(self)
        if dlg.exec():
            prof = dlg.build_profile()
            if prof is None:
                QMessageBox.warning(self, "Invalid Proxy", "Host / IP cannot be empty.")
                return
            self.profiles.append(prof)
            self.store.save(self.profiles)
            self.refresh_table()
            self.profiles_changed.emit()

    def _connect_selected(self) -> None:
        prof = self._selected_profile()
        if prof is None:
            QMessageBox.information(self, "No Profile Selected", "Select a VPN or Proxy profile first.")
            return
        self.connect_requested.emit(prof)

    def _remove_selected(self) -> None:
        row = self.table.currentRow()
        if not (0 <= row < len(self.profiles)):
            return
        prof = self.profiles[row]
        if self.manager.active_profile and self.manager.active_profile.id == prof.id:
            self.disconnect_requested.emit()
        self.profiles.pop(row)
        self.store.save(self.profiles)
        self.refresh_table()
        self.profiles_changed.emit()

    def update_profile_ping(self, profile_id: str, avg_ms: float | None, jitter_ms: float | None, loss_pct: float) -> None:
        changed = False
        for prof in self.profiles:
            if prof.id == profile_id:
                prof.last_ping_ms = avg_ms
                prof.last_jitter_ms = jitter_ms
                prof.last_loss_pct = loss_pct
                changed = True
        if changed:
            self.store.save(self.profiles)
            self.refresh_table()
