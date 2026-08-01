"""Axonyx Cubie diagnostic tool — Qt6 stylesheet (shared with Luckfox diag)."""

APP_STYLE = """
QMainWindow, QWidget {
    background-color: #12181a;
    color: #e8ece9;
    font-family: "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame#headerBar { background-color: #1b3a2f; border-bottom: 1px solid #2d5244; }
QLabel#brandTitle { font-size: 15px; font-weight: 600; color: #f7f8f6; }
QLabel#connBadge { padding: 4px 10px; border-radius: 12px; font-weight: 600; }
QLabel#connBadge[connected="true"] { background-color: #1f4d38; color: #8fd4a8; }
QLabel#connBadge[connected="false"] { background-color: #2a2f2e; color: #8a9690; }
QLineEdit, QComboBox, QPlainTextEdit { background-color: #1a2224; border: 1px solid #2f3d38;
    border-radius: 6px; padding: 6px 8px; color: #e8ece9; }
QTabWidget::pane { border: 1px solid #2f3d38; border-radius: 8px; background-color: #161d1f; }
QTabBar::tab { background-color: #1a2224; color: #9aa8a1; padding: 10px 18px; }
QTabBar::tab:selected { background-color: #1b3a2f; color: #f7f8f6; font-weight: 600; }
QPushButton { background-color: #2a3d34; border: 1px solid #3d5548; border-radius: 6px;
    padding: 8px 14px; color: #f7f8f6; font-weight: 600; }
QPushButton#primaryBtn { background-color: #4a6741; border-color: #5c7d52; }
QPushButton#dangerBtn { background-color: #5c2a2a; border-color: #8b2e2e; }
QLabel#hintLabel { color: #7a8a82; font-size: 12px; }
QLabel#keyLabel { color: #5c6b63; font-family: Consolas; font-size: 11px; }
QFrame#streamPanel { background-color: #0d1112; border: 1px solid #2f3d38; border-radius: 10px; }
QLabel#streamTitle { font-weight: 600; color: #c9d4cc; }
QLabel#streamView { background-color: #080b0c; border: 1px solid #24302a; border-radius: 8px; color: #5c6b63; }
QLabel#streamStatus { color: #7a8a82; font-size: 12px; }
QStatusBar { background-color: #1a2224; color: #9aa8a1; border-top: 1px solid #2f3d38; }
QSplitter::handle { background-color: #2f3d38; width: 2px; }
"""
