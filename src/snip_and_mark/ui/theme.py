DARK_QSS = """
QMainWindow, QDialog {
    background-color: #1E2025;
    color: #F3F4F6;
    font-family: "Segoe UI", sans-serif;
    font-size: 9.5pt;
}

QWidget {
    color: #E5E7EB;
    font-family: "Segoe UI", sans-serif;
    font-size: 9.5pt;
}

QToolBar {
    background-color: #252830;
    border: none;
    border-bottom: 1px solid #343944;
    spacing: 4px;
    padding: 4px 8px;
}

QFrame#PropertiesBar, QWidget#PropertiesBar {
    background-color: #22252C;
    border-bottom: 1px solid #343944;
}

QWidget#ToolPalette {
    background-color: #252830;
    border-right: 1px solid #343944;
}

QToolButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 5px 8px;
    color: #E5E7EB;
}

QToolButton:hover {
    background-color: #2F3440;
    border: 1px solid #3E4554;
}

QToolButton:pressed {
    background-color: #383E4C;
}

QToolButton:checked {
    background-color: #2563EB;
    border: 1px solid #60A5FA;
    color: #FFFFFF;
}

QToolButton#PrimaryActionBtn {
    background-color: #2563EB;
    border: 1px solid #3B82F6;
    color: #FFFFFF;
    font-weight: 600;
    padding: 5px 11px;
}

QToolButton#PrimaryActionBtn:hover {
    background-color: #1D4ED8;
}

QToolButton#PinActionBtn {
    background-color: #0F766E;
    border: 1px solid #14B8A6;
    color: #FFFFFF;
    font-weight: 600;
    padding: 5px 11px;
}

QToolButton#PinActionBtn:hover {
    background-color: #0D9488;
}

QPushButton {
    background-color: #2E323C;
    border: 1px solid #3F4554;
    border-radius: 5px;
    padding: 5px 12px;
    color: #F3F4F6;
}

QPushButton:hover {
    background-color: #393E4A;
    border-color: #525B70;
}

QPushButton:pressed {
    background-color: #252830;
}

QPushButton#AccentBtn {
    background-color: #2563EB;
    border: 1px solid #3B82F6;
    color: #FFFFFF;
    font-weight: 600;
}

QPushButton#AccentBtn:hover {
    background-color: #1D4ED8;
}

QSpinBox, QDoubleSpinBox, QComboBox, QLineEdit {
    background-color: #1A1C21;
    border: 1px solid #3A404D;
    border-radius: 4px;
    padding: 3px 6px;
    color: #F3F4F6;
    min-height: 22px;
}

QSpinBox, QDoubleSpinBox {
    padding-right: 18px;
}

QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border;
    subcontrol-position: top right;
    width: 16px;
    border-left: 1px solid #3A404D;
    border-bottom: 1px solid #3A404D;
    border-top-right-radius: 3px;
    background-color: #262A33;
}

QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border;
    subcontrol-position: bottom right;
    width: 16px;
    border-left: 1px solid #3A404D;
    border-bottom-right-radius: 3px;
    background-color: #262A33;
}

QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {
    background-color: #383E4C;
}

QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QLineEdit:focus {
    border-color: #3B82F6;
}

QComboBox::drop-down {
    border: none;
    width: 18px;
}

QComboBox QAbstractItemView {
    background-color: #252830;
    border: 1px solid #3F4554;
    selection-background-color: #2563EB;
    color: #F3F4F6;
}

QCheckBox {
    spacing: 5px;
    color: #E5E7EB;
}

QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border-radius: 3px;
    border: 1.5px solid #64748B;
    background-color: #14171D;
}

QCheckBox::indicator:hover {
    border-color: #94A3B8;
}

QCheckBox::indicator:checked {
    background-color: #2563EB;
    border-color: #60A5FA;
}

QGraphicsView {
    background-color: #181A1F;
    border: none;
}

QStatusBar {
    background-color: #22252C;
    border-top: 1px solid #343944;
    color: #9CA3AF;
}

QStatusBar::item {
    border: none;
}

QMenu {
    background-color: #252830;
    border: 1px solid #3F4554;
    padding: 4px;
    color: #F3F4F6;
}

QMenu::item {
    padding: 6px 22px 6px 12px;
    border-radius: 4px;
}

QMenu::item:selected {
    background-color: #2563EB;
    color: #FFFFFF;
}

QMenu::separator {
    height: 1px;
    background: #343944;
    margin: 4px 8px;
}

QFrame#PropsSep {
    background-color: #343944;
    max-width: 1px;
    min-width: 1px;
    margin: 4px 4px;
}
"""
