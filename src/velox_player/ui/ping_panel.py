"""Multi-server & VPN node Ping Scanner dock panel."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from velox_player.network.ping_scanner import PingResult, PingTarget

from .dialogs import AddPingTargetDialog

QUALITY_COLORS = {
    "Excellent": "#56d364",
    "Good": "#39c5cf",
    "Fair": "#f0b429",
    "Poor": "#ff7b72",
    "Unreachable": "#8b949e",
}


class PingScannerPanel(QWidget):
    """Multi-server latency scanner UI with 'Pick Fastest & Connect'."""

    scan_all_requested = Signal()
    pick_fastest_requested = Signal()
    connect_node_requested = Signal(str)  # profile_id

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.custom_targets: list[PingTarget] = [
            PingTarget(id="ref:cloudflare", name="Cloudflare Edge (Ref)", host="1.1.1.1", port=443, kind="stream"),
            PingTarget(id="ref:google", name="Google DNS (Ref)", host="8.8.8.8", port=443, kind="stream"),
        ]
        self._results: list[PingResult] = []
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # Controls Row
        top_row = QHBoxLayout()
        self.btn_scan = QPushButton("Scan All Nodes")
        self.btn_scan.setObjectName("PrimaryBtn")
        self.btn_fastest = QPushButton("Fastest & Connect")
        self.btn_fastest.setObjectName("SuccessBtn")
        self.btn_add = QPushButton("+ Target")

        self.btn_scan.clicked.connect(self.scan_all_requested.emit)
        self.btn_fastest.clicked.connect(self.pick_fastest_requested.emit)
        self.btn_add.clicked.connect(self._add_custom_target)

        top_row.addWidget(self.btn_scan)
        top_row.addWidget(self.btn_fastest)
        top_row.addWidget(self.btn_add)
        layout.addLayout(top_row)

        self.auto_ping_chk = QCheckBox("Auto-pick fastest VPN/Proxy before playing network streams")
        self.auto_ping_chk.setChecked(False)
        layout.addWidget(self.auto_ping_chk)

        self.summary_label = QLabel("Click 'Scan All Nodes' to measure RTT, jitter, and packet loss.")
        self.summary_label.setObjectName("Muted")
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)

        # Results Table
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Server / Node", "Type", "Ping", "Jitter", "Loss", "Quality"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)

        self.table.itemDoubleClicked.connect(self._on_row_activated)
        layout.addWidget(self.table, stretch=1)

        # Live Stream Telemetry Card
        live_card = QFrame()
        live_card.setObjectName("Card")
        lc_layout = QVBoxLayout(live_card)
        lc_layout.setContentsMargins(10, 8, 10, 8)
        lc_layout.setSpacing(3)

        live_title = QLabel("Active Stream & Route Telemetry")
        live_title.setStyleSheet("font-weight: 700; font-size: 12px;")
        self.live_ping_label = QLabel("Stream Host Ping: —")
        self.live_bitrate_label = QLabel("Bitrate: —  •  Dropped Frames: 0")
        self.live_bitrate_label.setObjectName("Muted")
        lc_layout.addWidget(live_title)
        lc_layout.addWidget(self.live_ping_label)
        lc_layout.addWidget(self.live_bitrate_label)
        layout.addWidget(live_card)

    def set_scanning(self, scanning: bool) -> None:
        self.btn_scan.setEnabled(not scanning)
        self.btn_fastest.setEnabled(not scanning)
        self.btn_scan.setText("Scanning..." if scanning else "Scan All Nodes")

    def set_results(self, results: list[PingResult]) -> None:
        self._results = results
        self.table.setRowCount(len(results))

        for row, res in enumerate(results):
            name_item = QTableWidgetItem(res.name)
            name_item.setToolTip(f"{res.host}:{res.port or 'ICMP'} ({res.method})")
            type_item = QTableWidgetItem(res.kind.upper())

            ping_txt = f"{res.avg_ms:.0f} ms" if res.avg_ms is not None else "Timeout"
            ping_item = QTableWidgetItem(ping_txt)
            ping_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            jitter_txt = f"{res.jitter_ms:.1f} ms" if res.jitter_ms is not None else "—"
            jitter_item = QTableWidgetItem(jitter_txt)
            jitter_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            loss_item = QTableWidgetItem(f"{res.loss_pct:.0f}%")
            loss_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            qual_item = QTableWidgetItem(res.quality)
            color = QColor(QUALITY_COLORS.get(res.quality, "#8b949e"))
            qual_item.setForeground(color)
            ping_item.setForeground(color)

            self.table.setItem(row, 0, name_item)
            self.table.setItem(row, 1, type_item)
            self.table.setItem(row, 2, ping_item)
            self.table.setItem(row, 3, jitter_item)
            self.table.setItem(row, 4, loss_item)
            self.table.setItem(row, 5, qual_item)

        reachable = [r for r in results if r.reachable]
        if reachable:
            best = reachable[0]
            self.summary_label.setText(
                f"Best route: {best.name} ({best.avg_ms:.0f} ms, {best.loss_pct:.0f}% loss via {best.method})"
            )
        elif results:
            self.summary_label.setText("All scanned targets timed out or were unreachable.")

    def update_live_telemetry(
        self,
        host: str | None,
        ping_ms: float | None,
        bitrate_kbps: float,
        lost_frames: int,
    ) -> None:
        if host and ping_ms is not None:
            quality = (
                "Excellent" if ping_ms < 45 else "Good" if ping_ms < 100 else "Fair" if ping_ms < 180 else "Poor"
            )
            self.live_ping_label.setText(f"Stream Host ({host}): {ping_ms:.0f} ms ({quality})")
        elif host:
            self.live_ping_label.setText(f"Stream Host ({host}): measuring...")
        else:
            self.live_ping_label.setText("Stream Host Ping: —")

        if bitrate_kbps > 0:
            self.live_bitrate_label.setText(
                f"Bitrate: {bitrate_kbps:.0f} kbps  •  Dropped Frames: {lost_frames}"
            )
        else:
            self.live_bitrate_label.setText(f"Bitrate: —  •  Dropped Frames: {lost_frames}")

    def _add_custom_target(self) -> None:
        dlg = AddPingTargetDialog(self)
        if dlg.exec():
            target = dlg.build_target()
            if target is not None:
                self.custom_targets.append(target)
                self.scan_all_requested.emit()

    def _on_row_activated(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._results):
            target_id = self._results[row].target_id
            if target_id.startswith("profile:"):
                self.connect_node_requested.emit(target_id.split(":", 1)[1])
