"""Dark VLC-inspired stylesheet for VeloxPlayer."""

DARK_STYLESHEET = """
QMainWindow, QDialog {
    background-color: #0e1117;
    color: #e6edf3;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QWidget {
    color: #e6edf3;
}

QFrame#TopBar, QFrame#ControlBar {
    background-color: #161b22;
    border: 1px solid #262c36;
    border-radius: 8px;
}

QFrame#Card {
    background-color: #161b22;
    border: 1px solid #262c36;
    border-radius: 8px;
}

QFrame#VideoSurface {
    background-color: #05070a;
    border: 1px solid #21262d;
    border-radius: 8px;
}

QPushButton {
    background-color: #21262d;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 6px 12px;
    color: #e6edf3;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #2b313a;
    border-color: #484f58;
}

QPushButton:pressed {
    background-color: #1a1f26;
}

QPushButton#PrimaryBtn {
    background-color: #ff7a1a;
    border-color: #ff8e3c;
    color: #0e1117;
    font-weight: 700;
}

QPushButton#PrimaryBtn:hover {
    background-color: #ff8f3d;
}

QPushButton#SuccessBtn {
    background-color: #1f6feb;
    border-color: #388bfd;
    color: #ffffff;
    font-weight: 600;
}

QPushButton#SuccessBtn:hover {
    background-color: #2b7bf0;
}

QPushButton#DangerBtn {
    background-color: #8b2635;
    border-color: #b5384a;
    color: #ffffff;
}

QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {
    background-color: #0d1117;
    border: 1px solid #30363d;
    border-radius: 6px;
    padding: 5px 8px;
    color: #e6edf3;
}

QLineEdit:focus, QSpinBox:focus, QComboBox:focus {
    border-color: #ff7a1a;
}

QTabWidget::pane {
    border: 1px solid #262c36;
    background-color: #161b22;
    border-radius: 8px;
    top: -1px;
}

QTabBar::tab {
    background-color: #0e1117;
    color: #8b949e;
    border: 1px solid #262c36;
    border-bottom: none;
    padding: 7px 14px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 3px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #161b22;
    color: #ff7a1a;
}

QTableWidget, QListWidget {
    background-color: #0d1117;
    border: 1px solid #262c36;
    border-radius: 6px;
    gridline-color: #1f242d;
    selection-background-color: #1f2d3d;
}

QHeaderView::section {
    background-color: #161b22;
    color: #8b949e;
    border: none;
    border-bottom: 1px solid #262c36;
    padding: 6px;
    font-weight: 600;
}

QSlider::groove:horizontal {
    height: 6px;
    background: #262c36;
    border-radius: 3px;
}

QSlider::sub-page:horizontal {
    background: #ff7a1a;
    border-radius: 3px;
}

QSlider::handle:horizontal {
    background: #ffffff;
    border: 2px solid #ff7a1a;
    width: 14px;
    margin: -5px 0;
    border-radius: 7px;
}

QLabel#Muted {
    color: #8b949e;
    font-size: 12px;
}

QLabel#VpnBadgeOff {
    background-color: #21262d;
    border: 1px solid #30363d;
    border-radius: 12px;
    padding: 4px 10px;
    color: #8b949e;
    font-weight: 600;
}

QLabel#VpnBadgeOn {
    background-color: #123524;
    border: 1px solid #2ea043;
    border-radius: 12px;
    padding: 4px 10px;
    color: #56d364;
    font-weight: 600;
}
"""
