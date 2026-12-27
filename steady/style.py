"""Shared colors and type for the desktop window and its dialogs."""

from PySide6.QtGui import QColor, QFont, QFontInfo, QPalette

GREEN = "#086958"
MUTED = "#60716f"
RED = "#b43e2e"
AMBER = "#995c14"


def apply_theme(window):
    font = QFont()
    font.setFamilies(
        [
            "Microsoft YaHei UI",
            "PingFang SC",
            "Noto Sans CJK SC",
            "Source Han Sans SC",
            "sans-serif",
        ]
    )
    font.setPixelSize(14)
    font.setStyleStrategy(QFont.PreferAntialias)
    window.setFont(font)
    pal = window.palette()
    for role, color in (
        (QPalette.Window, "#f4f7f7"),
        (QPalette.WindowText, "#172e2a"),
        (QPalette.Base, "#ffffff"),
        (QPalette.Text, "#172e2a"),
        (QPalette.PlaceholderText, "#758884"),
        (QPalette.Highlight, GREEN),
        (QPalette.HighlightedText, "#ffffff"),
        (QPalette.Button, "#ffffff"),
        (QPalette.ButtonText, "#22403b"),
    ):
        pal.setColor(role, QColor(color))
    window.setPalette(pal)
    # A local Qt style sheet with pixel sizes can reset inherited font families.
    family = QFontInfo(font).family().replace('"', "")
    window.setStyleSheet(f'QWidget {{ font-family: "{family}"; }}' + STYLE)


STYLE = """
QWidget { color: #172e2a; font-size: 14px; }
QMainWindow, QDialog { background: #f4f7f7; }
QWidget#header { background: #ffffff; border-bottom: 1px solid #e1e8e7; }
QFrame#panel { background: white; border: 1px solid #dfe8e6; border-radius: 15px; }
QFrame#row { background: white; border-top: 1px solid #eaf0ee; }
QFrame#row:hover { background: #f8fbfa; }
QLabel { background: transparent; border: 0; }
QLabel#brand { font-size: 21px; font-weight: 700; }
QLabel#word { font-size: 17px; color: #42746b; font-weight: 600; }
QLabel#title { font-size: 17px; font-weight: 600; }
QLabel#name { font-size: 14px; font-weight: 600; }
QLabel#hint { color: #617672; font-size: 13px; }
QLabel#tiny { color: #617672; font-size: 12px; }
QLabel#pill { color: #156e5e; background: #e7f6f1; font-size: 12px; font-weight: 600;
             border-radius: 9px; padding: 2px 8px; }
QLabel#divider { background: #dfe8e6; }
QPushButton {
    background: #fff; color: #27453f; font-size: 14px;
    padding: 0px 14px; min-height: 36px;
    border: 1px solid #d3e0dd; border-radius: 9px;
}
QPushButton:hover { background: #f1f8f6; border-color: #9dc3b9; }
QPushButton:pressed { background: #e4f1ee; }
QPushButton:focus, QComboBox:focus, QPlainTextEdit:focus { border-color: #168674; }
QPushButton#primary { background: #096b59; color: white; border-color: #096b59; font-weight: 600; padding: 0px 18px; }
QPushButton#primary:hover { background: #0b806c; border-color: #0b806c; }
QPushButton#primary:pressed { background: #07584b; }
QPushButton#primary:focus { border: 2px solid #63c7ae; }
QPushButton#primary:disabled { background: #a2c2ba; color: #fff; border-color: #a2c2ba; }
QPushButton#flat, QPushButton#tab, QPushButton#action {
    background: transparent; font-size: 13px; min-height: 28px; color: #4c615e;
    padding: 0px 8px; border: 1px solid transparent; border-radius: 7px;
}
QPushButton#flat:hover, QPushButton#action:hover, QPushButton#tab:hover { background: #eef5f3; color: #086958; }
QPushButton#flat:focus, QPushButton#action:focus, QPushButton#tab:focus { border-color: #81b4a8; }
QPushButton#action { padding: 0px; }
QPushButton#tab { padding: 0px 12px; }
QPushButton#tab:checked { background: #e2f3ed; color: #086958; font-weight: 600; }
QPushButton#flat:disabled, QPushButton:disabled { color: #899d99; }
QPlainTextEdit, QComboBox {
    background: #f9fbfb; border: 1px solid #d9e5e2; border-radius: 9px;
    padding: 8px 10px; selection-background-color: #086958; selection-color: #fff;
}
QComboBox { padding: 6px 10px; }
QComboBox QAbstractItemView { background: white; color: #172e2a; selection-background-color: #086958; selection-color: white; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: 0; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #cbdbd6; min-height: 28px; border-radius: 4px; }
QScrollBar::handle:vertical:hover { background: #97b6ae; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QProgressBar { background: #e5eeeb; border: none; border-radius: 3px; }
QProgressBar::chunk { background: #158472; border-radius: 3px; }
QCheckBox { spacing: 9px; }
QToolTip { background: #173834; color: #fff; border: 0; padding: 5px; font-size: 13px; }
"""
