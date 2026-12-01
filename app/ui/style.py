"""Hoja de estilos de la aplicacion (Qt Style Sheet)."""

from pathlib import Path

_ASSETS_DIR = Path(__file__).resolve().parent / "assets"

APP_STYLESHEET = """
QWidget {
    font-family: "Noto Sans", "Segoe UI", "DejaVu Sans", sans-serif;
    font-size: 13px;
    color: #1f2937;
}
QMainWindow, QWidget#root, QDialog {
    background: #f6f7f9;
}
QFrame#card {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 12px;
}
QLabel#title {
    font-size: 21px;
    font-weight: 700;
    color: #0f172a;
}
QLabel#subtitle {
    color: #6b7280;
}
QLabel#muted {
    color: #6b7280;
    font-size: 12px;
}
QLabel#hint {
    color: #6b7280;
    font-size: 12px;
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    padding: 8px 10px;
}
QLabel#rateChip {
    background: #eff6ff;
    color: #1d4ed8;
    border: 1px solid #bfdbfe;
    border-radius: 12px;
    padding: 4px 10px;
    font-weight: 600;
}
QLabel#rateChipWarning {
    background: #fffbeb;
    color: #b45309;
    border: 1px solid #fde68a;
    border-radius: 12px;
    padding: 4px 10px;
    font-weight: 600;
}
QPushButton#pendingBadge {
    background: #fff7ed;
    color: #c2410c;
    border: 1px solid #fed7aa;
    border-radius: 12px;
    padding: 4px 10px;
    font-weight: 600;
}
QPushButton#pendingBadge:hover {
    background: #ffedd5;
}
QPushButton#pendingBadge:disabled {
    background: #f8fafc;
    color: #94a3b8;
    border-color: #e5e7eb;
}
QLabel#imagePreview {
    background: #ffffff;
    border: 1px dashed #cbd5e1;
    border-radius: 10px;
    color: #94a3b8;
}
QLabel#emptyTitle {
    font-size: 17px;
    font-weight: 600;
    color: #374151;
}
QLineEdit, QComboBox, QPlainTextEdit {
    background: #ffffff;
    border: 1px solid #d1d5db;
    border-radius: 8px;
    padding: 6px 10px;
    min-height: 20px;
}
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {
    border: 1px solid #2563eb;
}
QLineEdit#search {
    padding-left: 12px;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background: #ffffff;
    color: #1f2937;
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    padding: 4px;
    outline: 0;
    selection-background-color: #eff6ff;
    selection-color: #1d4ed8;
}
QComboBox QAbstractItemView::item {
    min-height: 24px;
    padding: 2px 6px;
}
/* QSpinBox/QDoubleSpinBox se dejan sin reglas a propósito: cualquier QSS
   sobre ellos rompe las flechas nativas. La paleta clara de main.py ya
   garantiza fondo blanco y texto legible en cualquier tema del escritorio. */
QListView, QTreeView {
    background: #ffffff;
    color: #1f2937;
    selection-background-color: #dbeafe;
    selection-color: #111827;
    outline: 0;
}
QTableCornerButton::section {
    background: #f9fafb;
    border: none;
}
QToolTip {
    background: #111827;
    color: #ffffff;
    border: 1px solid #111827;
    padding: 6px 8px;
}
QPushButton {
    background: #ffffff;
    border: 1px solid #d1d5db;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 500;
}
QPushButton:hover {
    background: #f3f4f6;
}
QPushButton:pressed {
    background: #e5e7eb;
}
QPushButton:disabled {
    color: #9ca3af;
    background: #f9fafb;
    border-color: #e5e7eb;
}
QPushButton#primary {
    background: #2563eb;
    color: #ffffff;
    border: 1px solid #2563eb;
    font-weight: 600;
}
QPushButton#primary:hover {
    background: #1d4ed8;
    border-color: #1d4ed8;
}
QPushButton#danger {
    color: #b91c1c;
    border-color: #fecaca;
}
QPushButton#danger:hover {
    background: #fef2f2;
}
QPushButton#danger:disabled {
    color: #9ca3af;
    background: #f9fafb;
    border-color: #e5e7eb;
}
QPushButton#link {
    border: none;
    background: transparent;
    color: #2563eb;
    padding: 4px 6px;
}
QPushButton#link:hover {
    text-decoration: underline;
    background: transparent;
}
QTableView {
    background: #ffffff;
    alternate-background-color: #fbfcfd;
    border: 1px solid #e5e7eb;
    border-radius: 12px;
    gridline-color: transparent;
    selection-background-color: #dbeafe;
    selection-color: #111827;
}
QTableView::item {
    padding: 4px 8px;
    border-bottom: 1px solid #f1f5f9;
}
QHeaderView::section {
    background: #f9fafb;
    border: none;
    border-bottom: 1px solid #e5e7eb;
    padding: 9px 8px;
    font-weight: 600;
    color: #4b5563;
}
QHeaderView::section:first {
    border-top-left-radius: 12px;
}
QHeaderView::section:last {
    border-top-right-radius: 12px;
}
QCheckBox {
    spacing: 6px;
    color: #1f2937;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid #9ca3af;
    border-radius: 4px;
    background: #ffffff;
}
QCheckBox::indicator:hover {
    border-color: #2563eb;
}
QCheckBox::indicator:checked {
    background: #2563eb;
    border-color: #2563eb;
    image: url("__CHECK_ICON__");
}
QCheckBox::indicator:checked:hover {
    background: #1d4ed8;
    border-color: #1d4ed8;
}
QCheckBox::indicator:disabled {
    background: #f3f4f6;
    border-color: #d1d5db;
}
QCheckBox::indicator:checked:disabled {
    background: #bfdbfe;
    border-color: #bfdbfe;
}
QStatusBar {
    background: transparent;
    color: #6b7280;
}
QStatusBar::item {
    border: none;
}
QMenuBar {
    background: #f6f7f9;
    border-bottom: 1px solid #e5e7eb;
    padding: 2px 8px;
}
QMenuBar::item {
    padding: 4px 10px;
    border-radius: 6px;
}
QMenuBar::item:selected {
    background: #e5e7eb;
}
QMenu {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    padding: 4px;
}
QMenu::item {
    padding: 6px 24px 6px 12px;
    border-radius: 6px;
}
QMenu::item:selected {
    background: #eff6ff;
    color: #1d4ed8;
}
QDialogButtonBox QPushButton {
    min-width: 90px;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #cbd5e1;
    border-radius: 5px;
    min-height: 30px;
}
QScrollBar::handle:vertical:hover {
    background: #94a3b8;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background: #cbd5e1;
    border-radius: 5px;
    min-width: 30px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}
"""

APP_STYLESHEET = APP_STYLESHEET.replace(
    "__CHECK_ICON__", (_ASSETS_DIR / "check.png").as_posix()
)
