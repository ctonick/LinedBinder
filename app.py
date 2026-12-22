#!/usr/bin/env python3
"""
Lined Binder -- two-pane digital lined script binder (macOS, local only).

Left pane: facing sheets for the current script page, oldest shoot day first.
Right pane: the current lined page.

Nothing in this program opens a network connection. PDFs are rendered with
QtPdf (PDFium, in-process) and parsed with pypdf.
"""
import logging
import logging.handlers
import os
import platform
import sys
import traceback
from collections import OrderedDict

from PySide6.QtCore import (Qt, QSize, QTimer, QSettings, QUrl, QFileSystemWatcher,
                            QEvent, QObject, Signal)
from PySide6.QtGui import (QAction, QKeySequence, QPixmap, QDesktopServices, QImage,
                           QColor, QShortcut, QFont, QPalette, QPainter, QIcon)
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter,
    QScrollArea, QLabel, QListWidget, QHeaderView, QListWidgetItem, QDockWidget, QLineEdit,
    QTreeWidget, QTreeWidgetItem, QPushButton, QTableWidgetItem,
    QFileDialog, QMessageBox, QMenu, QInputDialog, QPlainTextEdit, QToolBar,
    QDialog, QDialogButtonBox, QFrame, QSizePolicy,
)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from linedbinder.library import Library, NewerLibraryError  # noqa: E402
from linedbinder.parser import page_sort_key  # noqa: E402
from linedbinder import __version__ as VERSION  # noqa: E402

# ---------------------------------------------------------------- error log
LOG_DIR = os.path.expanduser("~/Library/Logs/LinedBinder")
LOG_FILE = os.path.join(LOG_DIR, "lined_binder.log")
log = logging.getLogger("linedbinder")


def setup_logging():
    os.makedirs(LOG_DIR, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=2_000_000, backupCount=3,
                                             encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)
    if sys.stderr is not None:          # a windowed .app may have no stderr
        log.addHandler(logging.StreamHandler(sys.stderr))   # still visible in Terminal
    log.setLevel(logging.INFO)


def install_excepthook():
    """Any uncaught error: write it to the log and tell the user where it is,
    instead of the app silently misbehaving or vanishing."""
    def hook(etype, value, tb):
        log.error("Uncaught error:\n%s", "".join(traceback.format_exception(etype, value, tb)))
        try:
            box = QMessageBox()
            box.setIcon(QMessageBox.Warning)
            box.setWindowTitle(APP)
            box.setText("Something went wrong.")
            box.setInformativeText(
                f"{etype.__name__}: {value}\n\nThe details are in the error log. Your "
                f"library is saved after every change, so nothing should be lost.")
            rep_btn = box.addButton("Report This Problem…", QMessageBox.AcceptRole)
            show = box.addButton("Show Log in Finder", QMessageBox.ActionRole)
            box.addButton(QMessageBox.Ok)
            box.exec()
            if box.clickedButton() is show:
                reveal_in_finder(LOG_FILE)
            elif box.clickedButton() is rep_btn:
                w = next((x for x in QApplication.topLevelWidgets()
                          if hasattr(x, "report_problem")), None)
                if w is not None:
                    w.report_problem(prefill=f"The app showed an error: {etype.__name__}: {value}")
        except Exception:
            pass
    sys.excepthook = hook


def reveal_in_finder(path):
    import subprocess
    try:
        subprocess.run(["open", "-R", path], check=False)
    except Exception:
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

APP = "Lined Binder"


# ---------------------------------------------------------------- themes
THEME = {"name": "standard"}
# How script pages are drawn on screen: "normal", "dark" (lightness flipped,
# colors kept) or "dim" (paper tinted gray). Display only; files are untouched.
PAGE_LOOK = {"mode": "normal"}
try:
    import numpy as _np
except Exception:          # dark pages need numpy; the option is disabled without it
    _np = None

RETRO = {
    "lcd": "#3cff3c",       # bright LCD green
    "lcd_dim": "#2fae2f",   # dimmer green for secondary text
    "amber": "#e0bb55",     # title-bar gold
}

# An original late-90s "desktop media player" look: gunmetal panels,
# bevelled buttons, black LCD readouts with green text, gold accents.
RETRO_QSS = """
QMainWindow, QDialog, QMessageBox { background: #1e2030; }
QWidget { color: #e6e0c6; }
QLabel { color: #e6e0c6; background: transparent; }
QToolBar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #565b73, stop:0.45 #3a3d52, stop:1 #25273a);
    border: none; border-bottom: 2px solid #0d0e16;
    spacing: 3px; padding: 5px 6px;
}
QToolBar::separator {
    width: 2px; margin: 5px 7px;
    background: #10111a; border-right: 1px solid #6b7088;
}
QToolButton, QPushButton {
    color: #f0ead0; font-family: Verdana; font-size: 11px; font-weight: bold;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #767b95, stop:0.5 #545870, stop:1 #3c4056);
    border-style: solid; border-width: 2px;
    border-color: #a9afca #12131c #12131c #a9afca;
    padding: 3px 9px; margin: 1px; min-height: 16px;
}
QToolButton:hover, QPushButton:hover { color: #ffffff; }
QToolButton:checked {
    background: #26283a; color: #3cff3c;
    border-color: #12131c #a9afca #a9afca #12131c;
}
QToolButton:pressed, QPushButton:pressed {
    background: #34374b;
    border-color: #12131c #a9afca #a9afca #12131c;
    padding: 4px 8px 2px 10px;
}
QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser {
    background: #000000; color: #3cff3c;
    font-family: Menlo; font-size: 12px;
    border-style: solid; border-width: 2px;
    border-color: #0d0e16 #6b7088 #6b7088 #0d0e16;
    selection-background-color: #1430a8; selection-color: #ffffff;
    padding: 2px 4px;
}
QTreeWidget, QListWidget {
    background: #000000; color: #3cff3c;
    font-family: Arial; font-size: 13px;
    border-style: solid; border-width: 2px;
    border-color: #0d0e16 #6b7088 #6b7088 #0d0e16;
    outline: none;
}
QTreeWidget::item:selected, QListWidget::item:selected {
    background: #0b1fa8; color: #ffffff;
}
QLabel#paneTitle {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #4d5168, stop:1 #2b2d40);
    border-style: solid; border-width: 1px;
    border-color: #7a7f99 #0d0e16 #0d0e16 #7a7f99;
    padding: 3px 10px;
}
QLabel#lcd {
    background: #000000; color: #3cff3c;
    font-family: Menlo; font-size: 13px; font-weight: bold;
    border-style: solid; border-width: 2px;
    border-color: #0d0e16 #6b7088 #6b7088 #0d0e16;
    padding: 3px 8px;
}
QScrollArea { background: #1e2030; border: none; }
QWidget#sideBar, QWidget#navToggle, QDockWidget { background: #1e2030; }
QMainWindow::separator { background: #10111a; width: 4px; height: 4px; }
QWidget#centralArea { background: #1e2030; }
QFrame#warnBanner {
    background: #3a2600; border-style: solid; border-width: 3px;
    border-color: #ffd36b #6b4f00 #6b4f00 #ffd36b;
}
QFrame#warnBanner QLabel { color: #ffcc44; background: transparent; }
QFrame#warnBanner[level="info"] {
    background: #00223a; border-color: #7fd0ff #08405f #08405f #7fd0ff;
}
QFrame#warnBanner[level="info"] QLabel { color: #8fdcff; }
QLabel#warnIcon { font-size: 22px; font-weight: bold; }
QFrame#warnBanner QToolButton { color: #ffcc44; }
QFrame#warnBanner[level="info"] QToolButton { color: #8fdcff; }
QScrollArea > QWidget > QWidget { background: #1e2030; }
QScrollBar:vertical { background: #12131c; width: 14px; margin: 0; }
QScrollBar:horizontal { background: #12131c; height: 14px; margin: 0; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #f0d27a, stop:0.5 #c9a23e, stop:1 #8a6d20);
    border-style: solid; border-width: 1px;
    border-color: #fff0b8 #4a3a10 #4a3a10 #fff0b8;
    min-height: 28px; min-width: 28px;
}
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QSplitter::handle {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #10111a, stop:0.5 #6b7088, stop:1 #10111a);
}
QStatusBar {
    background: #000000; color: #3cff3c;
    font-family: Menlo; font-size: 11px;
    border-top: 2px solid #33364a;
}
QToolTip {
    background: #000000; color: #3cff3c;
    border: 1px solid #3cff3c; font-family: Menlo; font-size: 11px;
}
QMessageBox QTextEdit { min-width: 420px; }
QComboBox {
    background: #000000; color: #3cff3c;
    font-family: Menlo; font-size: 12px;
    border-style: solid; border-width: 2px;
    border-color: #0d0e16 #6b7088 #6b7088 #0d0e16;
    padding: 2px 6px; min-height: 18px;
    selection-background-color: #0b1fa8; selection-color: #ffffff;
}
QComboBox:editable { background: #000000; }
QComboBox QLineEdit { border: none; padding: 0; }
QComboBox::drop-down {
    width: 18px; border-left: 2px solid #33364a;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #767b95, stop:1 #3c4056);
}
QComboBox QAbstractItemView {
    background: #000000; color: #3cff3c;
    selection-background-color: #0b1fa8; selection-color: #ffffff;
    border: 1px solid #6b7088; outline: none;
}
QTableView, QTableWidget {
    background: #000000; color: #3cff3c;
    alternate-background-color: #0a0b10;
    gridline-color: #2a2c3e;
    font-family: Arial; font-size: 13px;
    border-style: solid; border-width: 2px;
    border-color: #0d0e16 #6b7088 #6b7088 #0d0e16;
    selection-background-color: #0b1fa8; selection-color: #ffffff;
    outline: none;
}
QTableView::item { padding: 2px 4px; }
QHeaderView { background: #1e2030; }
QHeaderView::section {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #565b73, stop:1 #2b2d40);
    color: #e0bb55; font-family: Verdana; font-size: 11px; font-weight: bold;
    padding: 4px 6px; border: none;
    border-right: 1px solid #10111a; border-bottom: 2px solid #10111a;
}
QTableCornerButton::section { background: #2b2d40; border: none; }
QCheckBox { color: #e6e0c6; spacing: 8px; }
QCheckBox::indicator {
    width: 14px; height: 14px; background: #000000;
    border-style: solid; border-width: 2px;
    border-color: #0d0e16 #6b7088 #6b7088 #0d0e16;
}
QCheckBox::indicator:checked { background: #3cff3c; }
QListWidget::indicator, QTreeWidget::indicator {
    width: 13px; height: 13px; background: #000000;
    border: 1px solid #6b7088;
}
QListWidget::indicator:checked, QTreeWidget::indicator:checked { background: #3cff3c; }
QMenu { background: #2a2c3e; color: #e6e0c6; border: 1px solid #6b7088; }
QMenu::item:selected { background: #0b1fa8; color: #ffffff; }
"""

# "Starship": an original take on late-80s starship control panels. Black
# panels, rounded color blocks in orange, peach and lavender, condensed caps.
# (Style only: the frame elbows of that look would need custom-drawn widgets.)
SS = {
    "orange": "#ff9c00", "peach": "#ffcc99", "lavender": "#cc99cc",
    "violet": "#9999ff", "salmon": "#ff9966", "sky": "#99ccff", "dim": "#b3a3d6",
}
SS_FONT = "Avenir Next Condensed"
STARSHIP_QSS = """
QMainWindow, QDialog, QMessageBox { background: #000000; }
QWidget { color: %(peach)s; font-family: "%(font)s"; }
QLabel { color: %(peach)s; background: transparent; }
QToolBar {
    background: #000000; border: none; border-bottom: 8px solid %(lavender)s;
    spacing: 4px; padding: 6px 8px;
}
QToolBar::separator { width: 10px; background: transparent; }
QToolButton, QPushButton {
    color: #000000; font-family: "%(font)s"; font-size: 13px; font-weight: bold;
    background: %(lavender)s; border: none; border-radius: 13px;
    padding: 4px 14px; margin: 1px; min-height: 18px;
}
QToolButton[tone="b"] { background: %(violet)s; }
QToolButton[tone="c"] { background: %(peach)s; }
QToolButton[tone="d"] { background: %(salmon)s; }
QToolButton:hover, QPushButton:hover { background: %(orange)s; }
QToolButton:checked { background: %(orange)s; color: #000000; }
QToolButton:pressed, QPushButton:pressed { background: #ffffff; }
QToolButton:disabled, QPushButton:disabled { background: #2a2433; color: #7d7090; }
QPushButton:default { background: %(orange)s; }
QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser {
    background: #000000; color: %(peach)s;
    font-family: "%(font)s"; font-size: 14px;
    border: 2px solid %(violet)s; border-radius: 10px;
    selection-background-color: %(orange)s; selection-color: #000000;
    padding: 3px 8px;
}
QTreeWidget, QListWidget {
    background: #000000; color: %(peach)s;
    font-family: "%(font)s"; font-size: 15px;
    border: none; border-left: 6px solid %(violet)s; outline: none;
}
QTreeWidget::item:selected, QListWidget::item:selected {
    background: %(orange)s; color: #000000;
}
QLabel#paneTitle {
    background: %(orange)s; color: #000000;
    border: none; border-top-left-radius: 18px; border-bottom-left-radius: 18px;
    padding: 7px 18px;
}
QLabel#lcd {
    background: #000000; color: %(orange)s;
    font-family: "%(font)s"; font-size: 15px; font-weight: bold;
    border: 2px solid %(orange)s; border-radius: 13px;
    padding: 2px 12px;
}
QScrollArea { background: #000000; border: none; }
QWidget#sideBar, QWidget#navToggle, QDockWidget { background: #000000; }
QMainWindow::separator { background: #000000; width: 6px; height: 6px; }
QWidget#centralArea { background: #000000; }
QFrame#warnBanner {
    background: #000000; border: 3px solid %(orange)s; border-radius: 18px;
}
QFrame#warnBanner QLabel { color: %(orange)s; background: transparent; }
QFrame#warnBanner[level="info"] { border-color: %(sky)s; }
QFrame#warnBanner[level="info"] QLabel { color: %(sky)s; }
QLabel#warnIcon { font-size: 22px; font-weight: bold; }
QFrame#warnBanner QToolButton { background: %(orange)s; color: #000000; }
QFrame#warnBanner[level="info"] QToolButton { background: %(sky)s; }
QScrollArea > QWidget > QWidget { background: #000000; }
QScrollBar:vertical { background: #000000; width: 14px; margin: 0; }
QScrollBar:horizontal { background: #000000; height: 14px; margin: 0; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background: %(lavender)s; border-radius: 6px; min-height: 28px; min-width: 28px;
}
QScrollBar::handle:hover { background: %(orange)s; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QSplitter::handle { background: %(violet)s; }
QStatusBar {
    background: #000000; color: %(peach)s; font-size: 13px;
    border-top: 6px solid %(orange)s;
}
QToolTip {
    background: #000000; color: %(peach)s;
    border: 2px solid %(lavender)s; border-radius: 8px; font-size: 13px;
}
QMessageBox QTextEdit { min-width: 420px; }
QComboBox {
    background: #000000; color: %(peach)s; font-size: 14px;
    border: 2px solid %(violet)s; border-radius: 10px;
    padding: 2px 8px; min-height: 18px;
    selection-background-color: %(orange)s; selection-color: #000000;
}
QComboBox:editable { background: #000000; }
QComboBox QLineEdit { border: none; padding: 0; }
QComboBox::drop-down {
    width: 20px; border: none; background: %(violet)s;
    border-top-right-radius: 8px; border-bottom-right-radius: 8px;
}
QComboBox QAbstractItemView {
    background: #000000; color: %(peach)s;
    selection-background-color: %(orange)s; selection-color: #000000;
    border: 2px solid %(violet)s; outline: none;
}
QTableView, QTableWidget {
    background: #000000; color: %(peach)s;
    alternate-background-color: #120d18; gridline-color: #2c2438;
    font-size: 14px; border: none; border-left: 6px solid %(violet)s;
    selection-background-color: %(orange)s; selection-color: #000000;
    outline: none;
}
QTableView::item { padding: 2px 4px; }
QHeaderView { background: #000000; }
QHeaderView::section {
    background: %(lavender)s; color: #000000; font-size: 13px; font-weight: bold;
    padding: 4px 8px; border: none; border-right: 3px solid #000000;
}
QTableCornerButton::section { background: %(lavender)s; border: none; }
QCheckBox, QRadioButton { color: %(peach)s; spacing: 8px; }
QCheckBox::indicator, QRadioButton::indicator {
    width: 14px; height: 14px; background: #000000;
    border: 2px solid %(violet)s; border-radius: 8px;
}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {
    background: %(orange)s; border-color: %(orange)s;
}
QListWidget::indicator, QTreeWidget::indicator {
    width: 13px; height: 13px; background: #000000;
    border: 2px solid %(violet)s; border-radius: 7px;
}
QListWidget::indicator:checked, QTreeWidget::indicator:checked {
    background: %(orange)s; border-color: %(orange)s;
}
QMenu { background: #000000; color: %(peach)s; border: 2px solid %(lavender)s; }
QMenu::item { padding: 4px 18px; }
QMenu::item:selected { background: %(orange)s; color: #000000; }
""" % dict(SS, font=SS_FONT)


# Per-theme settings used outside the stylesheet. "standard" uses the system look.
STYLED = {
    "retro": {"label": "Retro", "qss": lambda: RETRO_QSS, "accent": RETRO["amber"],
              "dim": RETRO["lcd_dim"], "readout": RETRO["lcd"],
              "heading_font": "Verdana", "heading_px": 12, "readout_font": "Menlo",
              "rest_px": None, "rest_weight": 400, "caption_px": 11,
              "title_block": False, "sep": "***"},
    "starship": {"label": "Starship", "qss": lambda: STARSHIP_QSS, "accent": SS["orange"],
                 "dim": SS["dim"], "readout": SS["peach"],
                 "heading_font": SS_FONT, "heading_px": 18, "readout_font": SS_FONT,
                 "rest_px": 16, "rest_weight": 600, "caption_px": 13,
                 "title_block": True, "sep": "·"},
}
THEME_LABELS = {"standard": "Standard", "standard_dark": "Standard Dark",
                "retro": "Retro", "starship": "Starship"}


def _set_color_scheme(dark):
    """Force the macOS dark appearance for this app (dark=True), or follow the
    system setting again (dark=False). Returns False if Qt can't (pre-6.8)."""
    try:
        hints = QApplication.styleHints()
        hints.setColorScheme(Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Unknown)
        return True
    except AttributeError:
        return False


def is_dark_ui():
    """Whether the Standard look is currently dark: always for Standard Dark,
    and for Standard when macOS is in Dark mode. Read from the requested color
    scheme, which is set at once, not from the palette, which lags behind."""
    if THEME["name"] == "standard_dark":
        return True
    try:
        scheme = QApplication.styleHints().colorScheme()
        if scheme in (Qt.ColorScheme.Dark, Qt.ColorScheme.Light):
            return scheme == Qt.ColorScheme.Dark
    except AttributeError:
        pass
    return QApplication.palette().color(QPalette.Window).lightness() < 128


def _light_palette():
    pal = QPalette()
    for role, c in ((QPalette.Window, "#ececec"), (QPalette.WindowText, "#1d1d1f"),
                    (QPalette.Base, "#ffffff"), (QPalette.AlternateBase, "#f4f4f5"),
                    (QPalette.Text, "#1d1d1f"), (QPalette.Button, "#ffffff"),
                    (QPalette.ButtonText, "#1d1d1f"), (QPalette.Highlight, "#0a63d6"),
                    (QPalette.HighlightedText, "#ffffff"), (QPalette.PlaceholderText, "#8a8a8e")):
        pal.setColor(role, QColor(c))
    return pal


def _dark_palette():
    """Fallback dark palette for Qt versions that can't force the dark appearance."""
    pal = QPalette()
    for role, c in ((QPalette.Window, "#1e1e1e"), (QPalette.WindowText, "#e6e6e6"),
                    (QPalette.Base, "#161616"), (QPalette.AlternateBase, "#232323"),
                    (QPalette.Text, "#e6e6e6"), (QPalette.Button, "#2b2b2b"),
                    (QPalette.ButtonText, "#e6e6e6"), (QPalette.Highlight, "#2f65ca"),
                    (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, "#2b2b2b"),
                    (QPalette.ToolTipText, "#e6e6e6"), (QPalette.PlaceholderText, "#8a8a8a")):
        pal.setColor(role, QColor(c))
    return pal


def styled():
    """The current theme's settings, or None for the standard system look."""
    return STYLED.get(THEME["name"])


def is_retro():
    """True for any styled theme (Retro, Starship): uppercase labels, readout, etc."""
    return THEME["name"] in STYLED


def accent_color():
    """Section headings and pane titles."""
    return QColor(styled()["accent"]) if styled() else secondary_color()


def secondary_color(strength=0.72):
    """Secondary-text gray that follows light/dark mode: the window text color
    blended toward the background. Higher strength = darker (in light mode).
    The system placeholder gray was too faint to read comfortably."""
    if styled():
        return QColor(styled()["dim"])
    pal = _dark_palette() if is_dark_ui() else _light_palette()
    fg, bg = pal.color(QPalette.WindowText), pal.color(QPalette.Window)
    mix = lambda a, b: int(a * strength + b * (1 - strength))
    return QColor(mix(fg.red(), bg.red()), mix(fg.green(), bg.green()),
                  mix(fg.blue(), bg.blue()))
UNFILED = "__unfiled__"
REPORT = "__report__"
SCENE = "__scene__"     # scene-mode list keys: SCENE \t scene \t first page


# --------------------------------------------------------------- rendering
class Renderer:
    """Renders single-page PDFs to pixmaps, with a small LRU cache."""

    def __init__(self, limit=80):
        self.cache = OrderedDict()
        self.docs = OrderedDict()
        self.limit = limit

    def _doc(self, path):
        if path in self.docs:
            self.docs.move_to_end(path)
            return self.docs[path]
        doc = QPdfDocument()
        doc.load(path)
        self.docs[path] = doc
        if len(self.docs) > self.limit:
            self.docs.popitem(last=False)
        return doc

    @staticmethod
    def _with_shadow(img, dpr):
        """Page on a soft drop shadow, drawn once per render and cached."""
        r = max(2, int(6 * dpr))
        out = QImage(img.width() + 2 * r, img.height() + 2 * r, QImage.Format_ARGB32_Premultiplied)
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.setPen(Qt.NoPen)
        for i in range(r, 0, -1):          # layered translucent rects ~ blur
            p.setBrush(QColor(0, 0, 0, int(36 / r)))
            p.drawRoundedRect(r - i, r - i + int(dpr), img.width() + 2 * i, img.height() + 2 * i,
                              i, i)
        p.drawImage(r, r, img)
        p.end()
        return out

    def aspect(self, path):
        """Page width / height (defaults to US Letter)."""
        doc = self._doc(path)
        if doc.pageCount() < 1:
            return 612 / 792
        pt = doc.pagePointSize(0)
        return pt.width() / max(pt.height(), 1)

    @staticmethod
    def _dark(img):
        """Flip lightness but keep hue and saturation: paper goes near-black,
        black text light gray, and red/blue camera lines stay red/blue.
        Per pixel, c' = c + 255 - max(r,g,b) - min(r,g,b), then mapped into a
        softer range so neither paper nor text is pure black/white."""
        img = img.convertToFormat(QImage.Format_RGB32)
        w, h, bpl = img.width(), img.height(), img.bytesPerLine()
        buf = _np.frombuffer(img.constBits(), dtype=_np.uint8,
                             count=bpl * h).reshape(h, bpl // 4, 4)[:, :w, :3]
        c = buf.astype(_np.int16)
        mx = c.max(axis=2, keepdims=True)
        mn = c.min(axis=2, keepdims=True)
        out = c + 255 - mx - mn
        lo, hi = 26, 222
        out = (lo + out * (hi - lo) // 255).astype(_np.uint8)
        full = _np.empty((h, w, 4), dtype=_np.uint8)
        full[:, :, :3] = out
        full[:, :, 3] = 255
        return QImage(full.data, w, h, w * 4, QImage.Format_RGB32).copy()

    @staticmethod
    def _dim(img):
        """Tint the paper a warm gray; ink stays as it is, only darker."""
        img = img.convertToFormat(QImage.Format_RGB32)
        p = QPainter(img)
        p.setCompositionMode(QPainter.CompositionMode_Multiply)
        p.fillRect(img.rect(), QColor(158, 152, 142))
        p.end()
        return img

    def pixmap(self, path, width_px, dpr):
        key = (path, int(width_px), dpr, PAGE_LOOK["mode"])
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key]
        doc = self._doc(path)
        if doc.pageCount() < 1:
            return None
        pt = doc.pagePointSize(0)
        w = max(50, int(width_px * dpr))
        h = int(w * pt.height() / max(pt.width(), 1))
        img = doc.render(0, QSize(w, h))
        if img.isNull():
            return None
        # Flatten transparency onto white so pages read like paper.
        if img.hasAlphaChannel():
            bg = QImage(img.size(), QImage.Format_RGB32)
            bg.fill(Qt.white)
            p = QPainter(bg)
            p.drawImage(0, 0, img)
            p.end()
            img = bg
        look = PAGE_LOOK["mode"]
        try:
            if look == "dark" and _np is not None:
                img = self._dark(img)
            elif look == "dim":
                img = self._dim(img)
        except Exception:
            log.exception("Page appearance '%s' failed; showing the normal page", look)
        img = self._with_shadow(img, dpr)
        pm = QPixmap.fromImage(img)
        pm.setDevicePixelRatio(dpr)
        self.cache[key] = pm
        if len(self.cache) > self.limit:
            self.cache.popitem(last=False)
        return pm


class PageWidget(QFrame):
    """A caption plus one rendered page. Right-click for filing actions."""

    def __init__(self, item, caption, window):
        super().__init__()
        self.item = item
        self.main = window
        self.setFrameShape(QFrame.NoFrame)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 12)
        lay.setSpacing(4)
        self.caption = QLabel(caption)
        cap_px = styled()["caption_px"] if styled() else 11
        self.caption.setStyleSheet(f"color: {secondary_color().name()}; font-size: {cap_px}px;")
        self.caption.setContentsMargins(6, 0, 0, 0)
        self.caption.setTextInteractionFlags(Qt.TextSelectableByMouse)
        # Captions wrap and are never wider than the page below them (a long
        # caption would otherwise widen the pane and add sideways scrolling).
        self.caption.setWordWrap(True)
        self.caption.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        self.caption.setMinimumWidth(1)
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.image.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        lay.addWidget(self.caption, 0, Qt.AlignHCenter)   # lines up with the page edge
        lay.addWidget(self.image)

    def render(self, width_px):
        self.caption.setFixedWidth(max(80, int(width_px)))   # exactly the page's width
        pm = self.main.renderer.pixmap(self.main.lib.page_path(self.item),
                                         width_px, self.devicePixelRatioF())
        if pm is None:
            self.image.setText("(could not render page)")
        else:
            self.image.setPixmap(pm)

    def contextMenuEvent(self, ev):
        self.main.page_context_menu(self.item, ev.globalPos())


class Pane(QScrollArea):
    """
    Scrollable vertical stack of PageWidgets.
    Zoom modes: "width" (fit width), "page" (whole page visible), or
    "custom" (a multiple of the viewport width, from +/- or pinch).
    """

    MIN_RATIO, MAX_RATIO = 0.2, 5.0

    def __init__(self, title, renderer=None):
        super().__init__()
        self.renderer = renderer
        self.setWidgetResizable(True)
        self.setAlignment(Qt.AlignHCenter)
        self.setFrameShape(QFrame.NoFrame)
        self.container = QWidget()
        self.layout_ = QVBoxLayout(self.container)
        self.layout_.setContentsMargins(10, 8, 10, 8)
        self.header = QLabel()
        self.header.setObjectName("paneTitle")
        self.header.setTextFormat(Qt.RichText)
        self.header.setWordWrap(True)
        self.header.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        self.header.setMinimumWidth(1)
        self.header.setContentsMargins(6, 4, 0, 4)
        self.set_title(title)
        self.layout_.addWidget(self.header)
        self.layout_.addStretch(1)
        self.setWidget(self.container)
        self.pages = []
        self.placeholder = None
        self.mode, self.ratio = "width", 1.0
        self._last_width = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self.rerender)
        self._zoom_timer = QTimer(self)
        self._zoom_timer.setSingleShot(True)
        self._zoom_timer.setInterval(40)
        self._zoom_timer.timeout.connect(self._rerender_keep_position)

    # ---- content
    def clear(self):
        for w in self.pages:
            w.setParent(None)
            w.deleteLater()
        self.pages = []
        if self.placeholder is not None:
            self.placeholder.setParent(None)
            self.placeholder = None

    def set_pages(self, widgets, placeholder_text=None):
        self.clear()
        insert_at = 1
        if not widgets and placeholder_text:
            self.placeholder = QLabel(placeholder_text)
            self.placeholder.setWordWrap(True)
            self.placeholder.setStyleSheet("color: palette(mid); padding: 40px 10px;")
            self.layout_.insertWidget(insert_at, self.placeholder)
        for w in widgets:
            self.layout_.insertWidget(insert_at, w)
            insert_at += 1
        self.pages = widgets
        self.verticalScrollBar().setValue(0)
        self.horizontalScrollBar().setValue(0)
        self.rerender()

    def set_title(self, text):
        """'Facing — script page 22 (2 sheets)' -> bold first part, gray rest."""
        if " — " in text:
            main, rest = text.split(" — ", 1)
        else:
            main, rest = text, ""
        gray = secondary_color().name()
        t = styled()
        if t:
            on_block = t["title_block"]          # dark text on a colored block
            c_main = "#000000" if on_block else t["accent"]
            c_rest = "#000000" if on_block else t["readout"]
            html = (f"<span style='font-family:\"{t['heading_font']}\"; "
                    f"font-size:{t['heading_px']}px; font-weight:bold; letter-spacing:2px; "
                    f"color:{c_main}'>{main.upper()}</span>")
            if rest:
                size = f"font-size:{t['rest_px']}px; " if t["rest_px"] else ""
                html += (f"&nbsp;&nbsp;<span style='font-family:\"{t['readout_font']}\"; "
                         f"{size}font-weight:{t['rest_weight']}; color:{c_rest}'>"
                         f"{rest}</span>")
        else:
            html = f"<span style='font-size:14px; font-weight:600'>{main}</span>"
            if rest:
                html += f"&nbsp;&nbsp;<span style='color:{gray}'>{rest}</span>"
        self.header.setText(html)

    # ---- zoom
    def zoom_state(self):
        return (self.mode, self.ratio)

    def set_zoom_state(self, state, render=True):
        self.mode, self.ratio = state
        if render:
            self._rerender_keep_position()

    def set_mode(self, mode):
        self.mode = mode
        self._rerender_keep_position()

    def zoom_by(self, factor):
        base = self.viewport().width() - 24
        current = (self._last_width / base) if (self._last_width and base > 0) else self.ratio
        self.ratio = max(self.MIN_RATIO, min(self.MAX_RATIO, current * factor))
        self.mode = "custom"
        self._zoom_timer.start()

    def _target_width(self):
        vw = max(50, self.viewport().width() - 24)
        if self.mode == "custom":
            return int(vw * self.ratio)
        if self.mode == "page" and self.pages and self.renderer:
            cap = self.pages[0].caption.sizeHint().height()
            head = self.header.sizeHint().height() + self.layout_.spacing()
            avail_h = self.viewport().height() - head - cap - 4 - 12 - 16 - 12  # last 12: shadow
            aspect = self.renderer.aspect(self.main_page_path(self.pages[0]))
            return max(50, min(vw, int(avail_h * aspect)))
        return vw

    @staticmethod
    def main_page_path(w):
        return w.main.lib.page_path(w.item)

    def rerender(self):
        width = self._target_width()
        self._last_width = width
        vw = self.viewport().width() - 24
        # Wider than the viewport: let the content scroll sideways.
        self.container.setMinimumWidth(width + 24 if width > vw else 0)
        for w in self.pages:
            w.render(width)

    def _rerender_keep_position(self):
        v, h = self.verticalScrollBar(), self.horizontalScrollBar()
        fv = v.value() / v.maximum() if v.maximum() else 0
        fh = h.value() / h.maximum() if h.maximum() else 0.5
        self.rerender()

        def restore():
            v.setValue(int(fv * v.maximum()))
            h.setValue(int(fh * h.maximum()))
        QTimer.singleShot(0, restore)

    # ---- events
    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._timer.start()

    def viewportEvent(self, ev):
        # Trackpad pinch on macOS.
        if ev.type() == QEvent.NativeGesture and \
                ev.gestureType() == Qt.ZoomNativeGesture:
            self.zoom_by(1.0 + ev.value())
            return True
        return super().viewportEvent(ev)

    def wheelEvent(self, ev):
        # Cmd + scroll wheel zooms (Qt reports Cmd as ControlModifier on macOS).
        if ev.modifiers() & Qt.ControlModifier:
            dy = ev.angleDelta().y()
            if dy:
                self.zoom_by(1.1 if dy > 0 else 1 / 1.1)
            ev.accept()
            return
        super().wheelEvent(ev)


# ------------------------------------------------------------------ dialogs
class HistoryDialog(QDialog):
    def __init__(self, window, page):
        super().__init__(window)
        self.main = window
        self.page = page
        self.setWindowTitle(f"History: script page {page}")
        self.resize(640, 360)
        lay = QVBoxLayout(self)
        self.list = QListWidget()
        lay.addWidget(self.list)
        btns = QDialogButtonBox()
        self.restore_btn = btns.addButton("Restore selected", QDialogButtonBox.ActionRole)
        self.open_btn = btns.addButton("Open in Preview", QDialogButtonBox.ActionRole)
        btns.addButton(QDialogButtonBox.Close)
        btns.rejected.connect(self.reject)
        self.restore_btn.clicked.connect(self.restore)
        if window.lib.readonly:
            self.restore_btn.setEnabled(False)
            self.restore_btn.setToolTip("View-only: ask the binder's admin to restore.")
        self.open_btn.clicked.connect(self.open)
        lay.addWidget(btns)
        self.populate()

    def populate(self):
        self.list.clear()
        lib = self.main.lib
        imports = {i["seq"]: i for i in lib.data["imports"]}
        for it in lib.history_for(self.page):
            imp = imports.get(it["import_seq"], {})
            desc = (f"[{it['status'].upper():10}] {it['kind']:6} "
                    f"import #{it['import_seq']} ({imp.get('file', '?')}, {imp.get('imported_at', '')})")
            if it["kind"] == "facing":
                desc += (f"  slates {', '.join(it.get('slates', []))}"
                         f" ({', '.join(it.get('shoot_days') or [it.get('shoot_day') or '?'])})")
            elif it.get("overflow"):
                desc += f"  ({it['overflow']} sheet)"
            if it.get("manually_filed"):
                orig = (it.get("filed_from") or {}).get("script_page")
                desc += f"  (manually filed{', originally p.' + orig if orig else ''})"
            li = QListWidgetItem(desc)
            li.setData(Qt.UserRole, it["id"])
            self.list.addItem(li)

    def _sel(self):
        li = self.list.currentItem()
        return li.data(Qt.UserRole) if li else None

    def restore(self):
        iid = self._sel()
        if iid:
            self.main.lib.restore(iid)
            self.populate()
            self.main.refresh()

    def open(self):
        iid = self._sel()
        if iid:
            path = self.main.lib.page_path(self.main.lib.item(iid))
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))


class SetupsDialog(QDialog):
    """
    File a page by hand and/or say which setups are lined on it. Used when the
    lines and labels were drawn by hand and can't be read from the PDF.
    Lists the slates from the same delivery's facing sheets (all slates on
    request), pre-ticking ones the handwriting recognition seems to name.
    """

    def __init__(self, window, item, ask_page=True, kind="lined", preset=None):
        super().__init__(window)
        from PySide6.QtWidgets import QCheckBox, QDialogButtonBox
        self.lib, self.item = window.lib, item
        self.setWindowTitle("File as lined page" if ask_page else "Set Lined Setups")
        self.resize(420, 560)
        lay = QVBoxLayout(self)
        self.page = None
        if ask_page:
            lay.addWidget(QLabel("Script page number  (add \"cont\" for an overflow "
                                 "sheet, e.g. 5A cont):"))
            self.page = QLineEdit((preset or {}).get("page") or item.get("script_page") or "")
            lay.addWidget(self.page)
        self.lined = kind == "lined"
        self.same, self.other = self.lib.setup_candidates(item["id"])
        current = list(item.get("labels") or [])
        self.suggested = self.lib.suggest_setups(item["id"], self.same + self.other)
        self.ticked = set(current or self.suggested)
        if preset:
            self.ticked = set(preset["setups"])
        self.box = QWidget()
        bl = QVBoxLayout(self.box); bl.setContentsMargins(0, 6, 0, 0)
        bl.addWidget(QLabel("<b>Setups lined on this page</b>"))
        hint = ("Ticked: the earlier copy's setups, plus this day's slates for the same "
                "scene. Check against the page." if preset
                else "Ticked: read from the page." if current and not item.get("labels_manual")
                else "Ticked: set by hand earlier." if current
                else "Ticked: suggested from the handwriting. Check against the page."
                if self.suggested else "Nothing could be read from the page.")
        if self.same or self.other:
            hint += "  Listed: slates from this delivery's facing sheets."
        else:
            hint += ("  No slates could be read from the facing sheets (scanned or "
                     "handwritten paperwork): type the setups below.")
        note = QLabel(hint)
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {secondary_color().name()}; font-size: 11px;")
        bl.addWidget(note)
        self.list = QListWidget()
        bl.addWidget(self.list, 1)
        self.show_all = QCheckBox("Show every slate in the binder")
        self.show_all.toggled.connect(self._fill)
        bl.addWidget(self.show_all)
        self.extra = QLineEdit()
        self.extra.setPlaceholderText("Others not listed, e.g. 5A, 5B (commas)")
        bl.addWidget(self.extra)
        lay.addWidget(self.box, 1)
        self.box.setVisible(self.lined)
        if not self.lined:
            lay.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self._original = set() if preset else set(current)
        self._fill(False)

    def _collect(self):
        for i in range(self.list.count()):
            li = self.list.item(i)
            (self.ticked.add if li.checkState() == Qt.Checked
             else self.ticked.discard)(li.text())

    def _fill(self, show_all):
        if self.list.count():
            self._collect()
        self.list.clear()
        names = self.same + (self.other if show_all else [])
        names += [t for t in sorted(self.ticked) if t not in names]
        for n in names:
            li = QListWidgetItem(n)
            li.setFlags(li.flags() | Qt.ItemIsUserCheckable)
            li.setCheckState(Qt.Checked if n in self.ticked else Qt.Unchecked)
            self.list.addItem(li)

    def _accept(self):
        if self.page is not None and not self.page.text().strip():
            return
        self._collect()
        self.ticked |= {t.strip().upper() for t in self.extra.text().split(",") if t.strip()}
        self.accept()

    def result_values(self):
        """(page or None, setups or None). Setups is None when unchanged."""
        page = self.page.text().strip() if self.page is not None else None
        setups = None
        if self.lined and (self.ticked != self._original or not self._original):
            setups = sorted(self.ticked)
            if not setups and not self._original:
                setups = None
        return page, setups


class AdvancedSearchDialog(QDialog):
    """
    Search scenes by screenplay fields: location (with a checklist of every
    location name in the script, since one place often has several names),
    speaking character, INT/EXT, time of day, keywords, shot or not. Results
    update as you type; click a row to open that scene. Stays open while you
    browse.
    """

    COLS = ["Scene", "Page", "I/E", "Location", "Time", "Shot", "Characters"]

    def __init__(self, window):
        super().__init__(window)
        from PySide6.QtWidgets import (QComboBox, QCheckBox, QGridLayout, QTableWidget,
                                       QAbstractItemView)
        self.main = window
        self.setWindowTitle("Advanced Search — Scenes")
        self.resize(980, 620)
        self.setModal(False)
        self._details = []
        root = QHBoxLayout(self)

        # left: location checklist
        left = QVBoxLayout()
        left.addWidget(QLabel("<b>Locations</b> (tick any number)"))
        self.loc_filter = QLineEdit()
        self.loc_filter.setPlaceholderText("Filter list…")
        self.loc_filter.setClearButtonEnabled(True)
        self.loc_filter.textChanged.connect(self._filter_locations)
        left.addWidget(self.loc_filter)
        self.loc_list = QListWidget()
        self.loc_list.itemChanged.connect(lambda _i: self._schedule())
        left.addWidget(self.loc_list, 1)
        row = QHBoxLayout()
        for text, state in (("Tick shown", True), ("Clear", False)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, st=state: self._tick_shown(st))
            row.addWidget(b)
        left.addLayout(row)
        lw = QWidget(); lw.setLayout(left); lw.setFixedWidth(300)
        root.addWidget(lw)

        # right: fields + results
        right = QVBoxLayout()
        g = QGridLayout()
        self.loc_text = QLineEdit()
        self.loc_text.setPlaceholderText("e.g. ray's house, ray's home   (commas = or)")
        self.character = QComboBox(); self.character.setEditable(True)
        self.ie = QComboBox(); self.ie.addItems(["Any", "INT", "EXT", "INT/EXT", "I/E"])
        self.time = QComboBox(); self.time.setEditable(True)
        self.keywords = QLineEdit()
        self.keywords.setPlaceholderText("words in the scene's script text (all must appear)")
        self.shot_only = QCheckBox("Shot scenes only")
        self.shot_only.setChecked(True)
        for r_, (label, w) in enumerate((("Location contains", self.loc_text),
                                         ("Character speaks", self.character),
                                         ("INT / EXT", self.ie), ("Time of day", self.time),
                                         ("Keywords", self.keywords))):
            g.addWidget(QLabel(label), r_, 0)
            g.addWidget(w, r_, 1)
        g.addWidget(self.shot_only, 5, 1)
        right.addLayout(g)
        self.count = QLabel()
        right.addWidget(self.count)
        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._open_selected)
        right.addWidget(self.table, 1)
        bottom = QHBoxLayout()
        copy = QPushButton("Copy List")
        copy.setToolTip("Copy the results as text (paste into an email, notes or a spreadsheet)")
        copy.clicked.connect(self._copy)
        reset = QPushButton("Reset")
        reset.clicked.connect(self._reset)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        bottom.addWidget(copy); bottom.addWidget(reset); bottom.addStretch(1); bottom.addWidget(close)
        right.addLayout(bottom)
        rw = QWidget(); rw.setLayout(right)
        root.addWidget(rw, 1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self.run)
        for w in (self.loc_text, self.keywords):
            w.textChanged.connect(self._schedule)
        for c in (self.character, self.time):
            c.editTextChanged.connect(self._schedule)
        self.ie.currentIndexChanged.connect(self._schedule)
        self.shot_only.toggled.connect(self._schedule)
        self.reload()

    # ---- data
    def reload(self):
        """Re-read the binder (after imports, conform, or a viewer update)."""
        lib = self.main.lib
        self._details = lib.scene_details() if lib else []
        checked = self._checked()
        self.loc_list.blockSignals(True)
        self.loc_list.clear()
        locs = {}
        for r in self._details:
            if r["location"] and not r["omitted"]:
                locs[r["location"]] = locs.get(r["location"], 0) + 1
        for loc, n in sorted(locs.items()):
            it = QListWidgetItem(f"{loc}  ({n})")
            it.setData(Qt.UserRole, loc)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if loc in checked else Qt.Unchecked)
            self.loc_list.addItem(it)
        self.loc_list.blockSignals(False)
        self._filter_locations(self.loc_filter.text())
        for combo, values in ((self.character, sorted({c for r in self._details
                                                       for c in r["characters"]})),
                              (self.time, sorted({r["time"] for r in self._details if r["time"]}))):
            cur = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(["Any"] + values)
            combo.setEditText(cur or "Any")
            combo.blockSignals(False)
        self.run()

    def _checked(self):
        return {self.loc_list.item(i).data(Qt.UserRole) for i in range(self.loc_list.count())
                if self.loc_list.item(i).checkState() == Qt.Checked}

    def _filter_locations(self, text):
        t = text.strip().lower()
        for i in range(self.loc_list.count()):
            it = self.loc_list.item(i)
            it.setHidden(bool(t) and t.replace("'", "") not in
                         it.data(Qt.UserRole).lower().replace("'", "").replace("’", ""))

    def _tick_shown(self, state):
        self.loc_list.blockSignals(True)
        for i in range(self.loc_list.count()):
            it = self.loc_list.item(i)
            if not it.isHidden():
                it.setCheckState(Qt.Checked if state else Qt.Unchecked)
        self.loc_list.blockSignals(False)
        self._schedule()

    def _schedule(self, *_):
        self._timer.start()

    def set_fields(self, location="", character="", keywords="", ie="", time=""):
        self.loc_text.setText(location)
        self.character.setEditText(character or "Any")
        self.keywords.setText(keywords)
        self.ie.setCurrentText(ie or "Any")
        self.time.setEditText(time or "Any")
        self.run()

    def _reset(self):
        self.set_fields()
        self.loc_filter.clear()
        self._tick_shown(False)

    # ---- search
    def run(self):
        lib = self.main.lib
        if not lib:
            return
        anyv = lambda v: "" if v.strip().lower() in ("", "any") else v.strip()
        res = lib.search_scenes(locations=self._checked(), location_text=self.loc_text.text(),
                                character=anyv(self.character.currentText()),
                                ie=anyv(self.ie.currentText()),
                                time=anyv(self.time.currentText()),
                                keyword=self.keywords.text(),
                                shot_only=self.shot_only.isChecked(), details=self._details)
        self._results = res
        self.table.blockSignals(True)
        self.table.setRowCount(len(res))
        for row, r in enumerate(res):
            shot = (f"✓ {', '.join(d.replace('Day ', 'D') for d in r['days'])}"
                    if r["shot"] else "")
            vals = [r["scene"], r["page"] or "", r["ie"], r["location"] or r["heading"],
                    r["time"], shot, ", ".join(r["characters"])]
            for col, v in enumerate(vals):
                item = QTableWidgetItem(str(v))
                if col == 3 and r["heading"]:
                    item.setToolTip(r["heading"])
                if col == 5 and r["slates"]:
                    item.setToolTip("Slates: " + ", ".join(r["slates"]))
                self.table.setItem(row, col, item)
        self.table.blockSignals(False)
        shot_n = sum(1 for r in res if r["shot"])
        self.count.setText(f"<b>{len(res)}</b> scene{'s' if len(res) != 1 else ''}"
                           + (f" ({shot_n} shot)" if not self.shot_only.isChecked() else ""))

    def _open_selected(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        r = self._results[rows[0].row()]
        if r["page"]:
            self.main.goto(f"{SCENE}\t{r['scene']}\t{r['page']}")

    def _copy(self):
        lines = ["\t".join(self.COLS)]
        for r in self._results:
            lines.append("\t".join([r["scene"], r["page"] or "", r["ie"],
                                    r["location"] or r["heading"], r["time"],
                                    ", ".join(r["days"]) if r["shot"] else "",
                                    ", ".join(r["characters"])]))
        QApplication.clipboard().setText("\n".join(lines))
        self.main.statusBar().showMessage(f"Copied {len(self._results)} scene(s).", 4000)


class LibraryWatcher(QObject):
    """
    View-only mode: checks the shared library for the admin's changes on a
    background thread, so a stalled network volume (NEXIS hiccup, Mac waking
    from sleep) can never freeze the window. Reports to the UI thread through
    a Qt signal (queued across threads automatically).
      ("unavailable",)           storage can't be reached
      ("available",)             it's back
      ("data", data, mtime)      the index changed; here is the new one
      ("newer", message)         written by a newer app version; watching stops
    """
    event = Signal(object)

    def __init__(self, root, last_mtime, interval=4.0):
        super().__init__()
        import threading
        self.root, self.last, self.interval = root, last_mtime, interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name="LibraryWatcher")

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()          # never join: the thread may be stuck in a stalled stat

    def _run(self):
        index = os.path.join(self.root, "library.json")
        unavailable = False
        while not self._stop.wait(self.interval):
            try:
                m = os.stat(index).st_mtime_ns
            except OSError:
                if not unavailable:
                    unavailable = True
                    self._emit(("unavailable",))
                continue
            if unavailable:
                unavailable = False
                self._emit(("available",))
            if m == self.last:
                continue
            try:
                snap = Library(self.root, readonly=True)
            except NewerLibraryError as exc:
                self._emit(("newer", str(exc)))
                return
            except Exception as exc:          # mid-save or flaky storage: next cycle
                log.warning("Background reload failed, will retry: %s", exc)
                continue
            if snap.recovered_from_backup:
                continue                      # index mid-save: read it next cycle
            self.last = snap._loaded_mtime
            self._emit(("data", snap.data, snap._loaded_mtime))

    def _emit(self, msg):
        # tagged with the library folder, so an event still queued from a
        # library that has since been closed is never applied to another one
        if not self._stop.is_set():
            self.event.emit((self.root,) + tuple(msg))


class SectionTree(QTreeWidget):
    """Tree whose top-level section rows open/close when clicked anywhere on
    the row (the triangle alone is a small target). Clicks on the triangle
    itself are left to Qt so they don't toggle twice."""

    def mousePressEvent(self, ev):
        pos = ev.position().toPoint() if hasattr(ev, "position") else ev.pos()
        idx = self.indexAt(pos)
        item = self.itemFromIndex(idx) if idx.isValid() else None
        if item is not None and item.parent() is None \
                and pos.x() >= self.visualRect(idx).left():
            item.setExpanded(not item.isExpanded())
            ev.accept()
            return
        super().mousePressEvent(ev)


# ------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("LinedBinder", "LinedBinder")
        self.renderer = Renderer()
        self.lib = None
        self.current = None
        self.watcher = QFileSystemWatcher(self)
        self.watcher.directoryChanged.connect(self._inbox_changed)
        self._inbox_timer = QTimer(self)
        self._inbox_timer.setSingleShot(True)
        self._inbox_timer.setInterval(3000)
        self._inbox_timer.timeout.connect(self.sync_inbox)
        self._pending_sizes = {}
        self._failed_imports = {}     # inbox files that failed: path -> (size, mtime)

        # Zoom per view: reports (single pane) open as whole pages, the
        # facing/lined spread opens fit-to-width.
        self.view = "dual"
        self._rebuilding = False
        self.role = "admin"
        # View-only mode: a background watcher checks the shared library every
        # 4 s (polling, because change notifications are unreliable on network
        # storage such as NEXIS).
        self._watcher_bg = None
        self.view_zoom = {"single": ("page", 1.0), "dual": ("width", 1.0)}
        self.resize(1500, 950)
        self._native_style = QApplication.instance().style().name()
        self._build_ui()
        self.apply_theme(self.settings.value("theme", "standard"), initial=True)
        self._restore_layout()
        path = self.settings.value("library")
        if path and os.path.isdir(path):
            # After the window is up, so a role prompt (if needed) gets focus.
            QTimer.singleShot(300, lambda: self._notice_then(lambda: self.open_library(path)))
        else:
            # Wait until the window is on screen and frontmost; a dialog
            # opened before that can come up without keyboard focus.
            QTimer.singleShot(500, lambda: self._notice_then(self._first_run))

    # ------------------------------------------------------------- notice
    NOTICE_VERSION = "1"
    NOTICE_TEXT = (
        "Lined Binder is a free, unsupported personal project, provided \u201cas is\u201d "
        "under the MIT License. It can misfile, misread or leave out information, and "
        "it isn\u2019t a system of record: check it against the script supervisor\u2019s "
        "original paperwork, and keep your own backups of the PDFs and of the library "
        "folder.\n\n"
        "You\u2019re responsible for following your production\u2019s confidentiality and "
        "security requirements. A diagnostic report can contain confidential material, "
        "including a screenshot if you add one: review it before sharing it.\n\n"
        "Lined Binder isn\u2019t affiliated with or endorsed by the makers of ScriptE, "
        "Avid (NEXIS) or any other company. Trademarks belong to their respective owners.")

    def show_notice(self, first_time=False):
        box = QMessageBox(self)
        box.setWindowTitle(APP)
        box.setIcon(QMessageBox.Information)
        box.setText("Before you start" if first_time else "Important")
        box.setInformativeText(self.NOTICE_TEXT)
        box.addButton("I Understand" if first_time else "OK", QMessageBox.AcceptRole)
        box.exec()
        if first_time:
            self.settings.setValue("notice_seen", self.NOTICE_VERSION)

    def _notice_then(self, fn):
        """Shows the notice once per Mac (and again if its text changes), then fn."""
        if self.settings.value("notice_seen") != self.NOTICE_VERSION:
            self._bring_to_front()
            self.show_notice(first_time=True)
        fn()

    # ------------------------------------------------------------- UI
    def _build_ui(self):
        self.setUnifiedTitleAndToolBarOnMac(True)
        tb = QToolBar("Main")
        tb.setMovable(False)
        tb.setFloatable(False)
        self.addToolBar(tb)

        def act(text, slot, shortcut=None, add=True, tip=None):
            a = QAction(text, self)
            a.triggered.connect(slot)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            if tip or shortcut:
                ks = QKeySequence(shortcut).toString(QKeySequence.NativeText) if shortcut else ""
                a.setToolTip(f"{tip or text}{'  ' + ks if ks else ''}")
            self.addAction(a)
            if add:
                tb.addAction(a)
            return a

        # (standard label, retro label) per toolbar button
        self._tb_labels = []

        def tbact(std, retro, *a, **kw):
            action = act(std, *a, **kw)
            self._tb_labels.append((action, std, retro))
            return action

        self.act_import = tbact("Import", "⏏ IMPORT", self.import_dialog, "Ctrl+I",
                                tip="Import script supervisor PDFs")
        self.act_sync = tbact("Sync Inbox", "SYNC", self.sync_inbox, "Ctrl+R",
                              tip="Import new PDFs from the inbox folder")
        tb.addSeparator()
        tbact("‹", "|◀", self.prev_page, "PgUp", tip="Previous page")
        tbact("›", "▶|", self.next_page, "PgDown", tip="Next page")
        tb.addSeparator()
        tbact("Fit Page", "PAGE", lambda: self._zoom_mode("page"), "Ctrl+9", tip="Fit page")
        tbact("Fit Width", "WIDTH", lambda: self._zoom_mode("width"), "Ctrl+8", tip="Fit width")
        tbact("−", "−", lambda: self._zoom(1 / 1.25), "Ctrl+-", tip="Zoom out")
        tbact("+", "+", lambda: self._zoom(1.25), "Ctrl+=", tip="Zoom in")
        act("", lambda: self._zoom(1.25), "Ctrl++", add=False)
        tb.addSeparator()
        self.undo_action = tbact("Undo", "UNDO", self.do_undo, "Ctrl+Z",
                                 tip="Undo the last change")
        self.undo_action.setEnabled(False)
        tbact("History", "HIST", self.show_history, "Ctrl+Y", tip="All versions of this page")
        tbact("Export…", "EXPORT", self.export_dialog, "Ctrl+E", tip="Export collated PDF")
        # Retro theme only: an LCD readout with a scrolling ticker.
        tb.addSeparator()
        self.lcd = QLabel()
        self.lcd.setObjectName("lcd")
        self.lcd.setFixedWidth(330)
        self.lcd_action = tb.addWidget(self.lcd)
        self._lcd_text, self._lcd_pos = "", 0
        self._lcd_timer = QTimer(self)
        self._lcd_timer.setInterval(220)
        self._lcd_timer.timeout.connect(self._lcd_tick)
        self.toolbar = tb
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search slate, p25, sc 49, text… (loc: char:)")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(280)
        self.search.returnPressed.connect(self.do_search)
        tb.addWidget(self.search)
        self.adv_action = tbact("Advanced…", "ADV", lambda: self.show_advanced_search(),
                                "Ctrl+Shift+F",
                                tip="Advanced search: scenes by location, character, "
                                    "INT/EXT, time of day, keywords")
        act("", lambda: (self.search.setFocus(), self.search.selectAll()), "Ctrl+F", add=False)

        vm = self.menuBar().addMenu("&View")
        self.order_slate = QAction("Facing sheets in slate order", self, checkable=True)
        self.order_day = QAction("Facing sheets in shoot-day order", self, checkable=True)
        from PySide6.QtGui import QActionGroup
        grp = QActionGroup(self)
        for a_ in (self.order_slate, self.order_day):
            grp.addAction(a_)
            vm.addAction(a_)
            a_.triggered.connect(self._order_changed)
        (self.order_day if self.settings.value("order") == "day"
         else self.order_slate).setChecked(True)
        vm.addSeparator()
        tm = vm.addMenu("UI Theme")
        self.theme_std = QAction("Standard (follows macOS Light/Dark)", self, checkable=True)
        self.theme_std_dark = QAction("Standard Dark", self, checkable=True)
        self.theme_retro = QAction("Retro", self, checkable=True)
        self.theme_starship = QAction("Starship", self, checkable=True)
        tgrp = QActionGroup(self)
        for a_ in (self.theme_std, self.theme_std_dark, self.theme_retro, self.theme_starship):
            tgrp.addAction(a_)
            tm.addAction(a_)
        self.theme_std.triggered.connect(lambda: self.apply_theme("standard"))
        self.theme_std_dark.triggered.connect(lambda: self.apply_theme("standard_dark"))
        self.theme_retro.triggered.connect(lambda: self.apply_theme("retro"))
        self.theme_starship.triggered.connect(lambda: self.apply_theme("starship"))

        pa = vm.addMenu("Page Appearance")
        pgrp = QActionGroup(self)
        self.look_actions = {}
        for key, label in (("normal", "Normal"), ("dark", "Dark"), ("dim", "Dim")):
            a_ = QAction(label, self, checkable=True)
            if key == "dark" and _np is None:
                a_.setEnabled(False)
                a_.setToolTip("Needs the numpy package (run setup.sh again)")
            a_.triggered.connect(lambda _=False, k=key: self.set_page_look(k))
            pgrp.addAction(a_)
            pa.addAction(a_)
            self.look_actions[key] = a_
        look = self.settings.value("page_look", "normal")
        if look not in self.look_actions or (look == "dark" and _np is None):
            look = "normal"
        PAGE_LOOK["mode"] = look
        self.look_actions[look].setChecked(True)

        em = self.menuBar().addMenu("&Edit")
        em.addAction(self.undo_action)

        hm = self.menuBar().addMenu("&Help")
        about = QAction(f"About {APP}", self)
        about.setMenuRole(QAction.AboutRole)      # macOS puts it in the app menu
        about.triggered.connect(self.show_about)
        hm.addAction(about)
        a = QAction(f"{APP} Read Me", self)
        a.triggered.connect(self.show_readme)
        hm.addAction(a)
        a = QAction("Important Notice…", self)
        a.triggered.connect(lambda: self.show_notice())
        hm.addAction(a)
        from linedbinder.build_info import PUBLIC_BUILD
        a = QAction("Save Diagnostic Report…" if PUBLIC_BUILD else "Report a Problem…", self)
        a.triggered.connect(lambda: self.report_problem())
        hm.addAction(a)
        a = QAction("Show Error Log in Finder", self)
        a.triggered.connect(lambda: reveal_in_finder(LOG_FILE))
        hm.addAction(a)

        m = self.menuBar().addMenu("&Binder")
        self.binder_actions = {}
        for text, slot in [("New Library…", self.new_library),
                           ("Open Library…", self.choose_library),
                           ("Change Role for This Binder…", self.change_role),
                           ("Conform to Script Revision…", lambda: self.conform_dialog()),
                           ("Set Inbox Folder…", self.choose_inbox),
                           ("Reveal Library in Finder", self.reveal_library)]:
            a = QAction(text, self)
            a.triggered.connect(slot)
            self.binder_actions[text] = a
            m.addAction(a)

        # Page list dock
        # Collapsible sections: one per "binder" (lined script, progress
        # reports, editor logs). Click a section to open/close it.
        self.page_list = SectionTree()
        self.page_list.setHeaderHidden(True)
        self.page_list.setColumnCount(2)
        hdr = self.page_list.header()
        hdr.setStretchLastSection(False)
        # Page numbers and section headings get the width they need; the
        # details column ("4 facing · prev draft") takes the rest and is the
        # one that shortens with "…" when the sidebar is narrow.
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        self.page_list.setFrameShape(QFrame.NoFrame)
        # Rows have different fonts (section headings vs entries, and Retro's
        # stylesheet fonts). Uniform row heights would size every row from the
        # first one, so painted rows and click targets drift apart down the list.
        self.page_list.setUniformRowHeights(False)
        self.page_list.setAttribute(Qt.WA_MacShowFocusRect, False)
        self.page_list.setIndentation(14)
        # Native macOS disclosure triangles on the section rows.
        self.page_list.setRootIsDecorated(True)
        self.page_list.setExpandsOnDoubleClick(False)
        self.page_list.setTextElideMode(Qt.ElideRight)
        self.page_list.currentItemChanged.connect(self._list_changed)
        self.page_list.itemExpanded.connect(lambda it: self._remember_expanded(it, True))
        self.page_list.itemCollapsed.connect(lambda it: self._remember_expanded(it, False))
        self._key_items = {}     # key -> QTreeWidgetItem
        self._section_keys = {}  # section name -> [keys in order]
        dock = QDockWidget("Pages")
        dock.setTitleBarWidget(QWidget())   # no "Pages" title bar; ⌘1 still toggles
        dock.setObjectName("pagesDock")
        from PySide6.QtWidgets import QToolButton, QButtonGroup
        side = QWidget()
        side.setObjectName("sideBar")
        side.setAttribute(Qt.WA_StyledBackground, True)   # let the theme paint it
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(4)
        toggle = QWidget()
        toggle.setObjectName("navToggle")
        toggle.setAttribute(Qt.WA_StyledBackground, True)
        tl = QHBoxLayout(toggle)
        tl.setContentsMargins(6, 6, 6, 2)
        tl.setSpacing(0)
        self.nav_buttons = {}
        grp = QButtonGroup(self)
        grp.setExclusive(True)
        for mode, text, tip in (("pages", "Pages", "List the lined script by page"),
                                ("scenes", "Scenes", "List the lined script by scene; "
                                                     "each scene opens on its first page")):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.clicked.connect(lambda _=False, m=mode: self.set_nav_mode(m))
            grp.addButton(b)
            tl.addWidget(b)
            self.nav_buttons[mode] = b
        self.nav_mode = self.settings.value("nav_mode", "pages")
        if self.nav_mode not in self.nav_buttons:
            self.nav_mode = "pages"
        self.nav_buttons[self.nav_mode].setChecked(True)
        self._scene_sel = None
        sl.addWidget(toggle)
        sl.addWidget(self.page_list, 1)
        dock.setWidget(side)
        dock.setFeatures(QDockWidget.DockWidgetMovable)
        dock.setMinimumWidth(90)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock)
        self.pagesdock = dock

        # Log dock
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        logdock = QDockWidget("Import Log")
        logdock.setObjectName("logDock")
        logdock.setWidget(self.log)
        # Floating by default so it never takes space from the viewer.
        self.addDockWidget(Qt.BottomDockWidgetArea, logdock)
        logdock.setFloating(True)
        logdock.resize(700, 320)
        logdock.hide()
        self.logdock = logdock

        vm = self.menuBar().addMenu("&Window")
        a = self.pagesdock.toggleViewAction()
        a.setText("Show Page List")
        a.setShortcut(QKeySequence("Ctrl+1"))
        vm.addAction(a)
        a = logdock.toggleViewAction()
        a.setText("Show Import Log")
        a.setShortcut(QKeySequence("Ctrl+2"))
        vm.addAction(a)
        a = QAction("Viewer Only (hide side panels)", self)
        a.setShortcut(QKeySequence("Ctrl+0"))
        a.triggered.connect(self.viewer_only)
        vm.addAction(a)
        self.addAction(a)
        a = QAction("Reset Layout", self)
        a.triggered.connect(self.reset_layout)
        vm.addAction(a)

        # Two panes
        self.left = Pane("Facing", self.renderer)
        self.right = Pane("Lined", self.renderer)
        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(4)
        split.setChildrenCollapsible(False)
        self.split = split
        self._dual_sizes = None   # last facing/lined split while both shown
        split.splitterMoved.connect(self._remember_split)
        split.addWidget(self.left)
        split.addWidget(self.right)
        split.setSizes([700, 700])
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        self.warn.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.warn.setStyleSheet("padding: 4px 10px; font-size: 11px;")
        self.warn.setTextFormat(Qt.RichText)
        self.warn.hide()
        # Page warnings: a colored banner across the top of the viewer, so
        # they can't be missed. (Low-confidence notes stay small, below.)
        from PySide6.QtWidgets import QToolButton
        self.banner = QFrame()
        self.banner.setObjectName("warnBanner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(12, 8, 10, 8)
        bl.setSpacing(10)
        self.banner_icon = QLabel("⚠")
        self.banner_icon.setObjectName("warnIcon")
        self.banner_icon.setAlignment(Qt.AlignTop)
        self.banner_text = QLabel()
        self.banner_text.setObjectName("warnText")
        self.banner_text.setWordWrap(True)
        self.banner_text.setTextFormat(Qt.RichText)
        self.banner_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.banner_more = QToolButton()
        self.banner_more.setObjectName("warnMore")
        self.banner_more.setAutoRaise(True)
        self.banner_more.clicked.connect(self._toggle_banner)
        bl.addWidget(self.banner_icon)
        bl.addWidget(self.banner_text, 1)
        bl.addWidget(self.banner_more, 0, Qt.AlignTop)
        self.banner.hide()
        self._banner_items, self._banner_open = [], False
        self._style_banner()
        central = QWidget()
        central.setObjectName("centralArea")
        central.setAttribute(Qt.WA_StyledBackground, True)
        cl = QVBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        cl.addWidget(self.banner)
        cl.addWidget(split, 1)
        cl.addWidget(self.warn)
        self.setCentralWidget(central)
        self.statusBar().setSizeGripEnabled(False)
        # Left/Right arrows turn pages while the panes or page list have focus,
        # without stealing arrow keys from the search field.
        for host in (central, self.page_list):
            for key, slot in (("Left", self.prev_page), ("Right", self.next_page)):
                sc = QShortcut(QKeySequence(key), host)
                sc.setContext(Qt.WidgetWithChildrenShortcut)
                sc.activated.connect(slot)

    def _remember_split(self, *_):
        if self.view == "dual" and self.right.isVisible():
            sz = self.split.sizes()
            if min(sz) > 100:
                self._dual_sizes = sz

    def _even_split(self):
        total = sum(self.split.sizes()) or 1400
        self._dual_sizes = [total // 2, total - total // 2]
        self.split.setSizes(self._dual_sizes)

    # ---------------------------------------------------------- themes
    def apply_theme(self, name, initial=False):
        if name not in THEME_LABELS:
            name = "standard"
        THEME["name"] = name
        app = QApplication.instance()
        if name in STYLED:
            _set_color_scheme(False)
            QTimer.singleShot(0, self._repalette_views)
            # Fusion honours stylesheets fully; the native macOS style doesn't.
            app.setStyle("Fusion")
            app.setStyleSheet(STYLED[name]["qss"]())
            self.setUnifiedTitleAndToolBarOnMac(False)
        else:
            app.setStyleSheet("")
            dark = name == "standard_dark"
            if _set_color_scheme(dark) or not dark:
                # Standard follows macOS Light/Dark; Standard Dark forces Dark.
                if self._native_style:
                    app.setStyle(self._native_style)
                if getattr(self, "_palette_forced", False):
                    app.setPalette(app.style().standardPalette())
                    self._palette_forced = False
            else:
                app.setStyle("Fusion")
                app.setPalette(_dark_palette())
                self._palette_forced = True
            self.setUnifiedTitleAndToolBarOnMac(True)
            # The appearance change lands a moment later; restyle what reads
            # the palette (banner, captions, lists) once it has, and once more
            # in case it was slow.
            QTimer.singleShot(150, self._after_appearance_change)
            QTimer.singleShot(700, self._after_appearance_change)
        for i, (action, std, retro) in enumerate(self._tb_labels):
            action.setText(retro if name == "retro"
                           else std.upper() if name == "starship" else std)
            w = self.toolbar.widgetForAction(action)
            if w is not None:
                # Starship: buttons cycle through panel colors
                tone = "abcd"[i % 4] if name == "starship" else ""
                w.setProperty("tone", tone)
                w.style().unpolish(w); w.style().polish(w)
        self.lcd_action.setVisible(name in STYLED)
        if hasattr(self, "banner"):
            self._render_banner()
        {"retro": self.theme_retro, "starship": self.theme_starship,
         "standard_dark": self.theme_std_dark}.get(
            name, self.theme_std).setChecked(True)
        self.settings.setValue("theme", name)
        self.renderer.cache.clear()
        if not initial:
            self.refresh()
            self._update_lcd()
        # Row heights depend on the theme's fonts: re-measure them once the new
        # stylesheet has settled, so click targets match the painted rows.
        QTimer.singleShot(0, self.page_list.doItemsLayout)

    def _repalette_views(self):
        """Lists and tables don't always pick up a Light/Dark switch made while
        the app runs (their viewports keep the old background), so hand them the
        application palette explicitly; under Retro/Starship, clear it so the
        stylesheet rules alone apply."""
        from PySide6.QtWidgets import QAbstractItemView
        for v in self.findChildren(QAbstractItemView):
            if styled():
                # Drop the palette we set for Standard, then let the Retro /
                # Starship stylesheet re-apply its own text and background
                # colors (setting any palette after it would override them).
                for w in (v, v.viewport()):
                    w.setPalette(QPalette())
                    w.style().unpolish(w)
                    w.style().polish(w)
            else:
                pal = _dark_palette() if is_dark_ui() else _light_palette()
                v.setPalette(pal)
                v.viewport().setPalette(pal)
            v.viewport().update()

    def _after_appearance_change(self):
        self._repalette_views()
        if styled():
            return
        if hasattr(self, "banner"):
            self._render_banner()
        self.refresh()

    def changeEvent(self, event):
        # Standard follows macOS: re-style when the system switches Light/Dark.
        if event.type() in (QEvent.ApplicationPaletteChange, QEvent.ThemeChange) \
                and not styled() and getattr(self, "lib", None) is not None \
                and not getattr(self, "_appearance_pending", False):
            self._appearance_pending = True

            def run():
                self._appearance_pending = False
                self._after_appearance_change()
            QTimer.singleShot(150, run)
        super().changeEvent(event)

    def set_page_look(self, mode):
        """Normal / Dark / Dim pages: display only (Export, Preview untouched)."""
        PAGE_LOOK["mode"] = mode
        self.settings.setValue("page_look", mode)
        self.renderer.cache.clear()
        self.refresh()

    def _update_lcd(self):
        if not is_retro():
            self._lcd_timer.stop()
            return
        p = self.current
        if not self.lib or not p:
            text = "LINED BINDER  ***  NO LIBRARY LOADED"
        elif p.startswith(REPORT):
            _, group, day, unit = p.split("\t")
            n = len(self.lib.reports_for(day or None, unit or None, group))
            text = f"{group.upper()}  ***  {day.upper()} {unit.upper()}  ***  {n} PG"
        elif p == UNFILED:
            text = f"UNFILED  ***  {len(self.lib.unfiled())} PAGE(S) NEED FILING"
        else:
            facing = self.lib.facing_for(p)
            carried = [] if facing else self.lib.carried_facing(p)
            shown = facing or carried
            days = sorted({d for f in shown for d in (f.get("shoot_days") or [])})
            slates = [s_ for f in shown for s_ in f.get("slates", [])]
            if carried:
                src = sorted({f["script_page"] for f in carried}, key=page_sort_key)
                head = f"PG {p}  ***  CONT. FROM P.{', P.'.join(src)}"
            else:
                head = f"PG {p}  ***  {len(facing)} FACING"
            text = (head + (f"  ***  {', '.join(days).upper()}" if days else "")
                    + (f"  ***  {' '.join(slates)}" if slates else ""))
        if self._scene_sel:
            sc = self._scene_sel.split("\t")[1]
            text = f"SC {sc}  ***  " + text
        if self.lib and self.lib.readonly:
            text += "  ***  VIEW ONLY"
        text = text.replace("***", styled()["sep"])
        self._lcd_text, self._lcd_pos = text, 0
        self._lcd_tick()
        if len(text) > self._lcd_chars():
            self._lcd_timer.start()
        else:
            self._lcd_timer.stop()

    def _lcd_chars(self):
        """How many characters the readout shows before it scrolls (Starship's
        condensed font fits more than Retro's 34)."""
        fm = self.lcd.fontMetrics()
        per = fm.horizontalAdvance("PG 12 · 3 FACING · DAY 7") / 24 or 9
        return max(20, int((self.lcd.contentsRect().width() - 8) / per) - 1)

    def _lcd_tick(self):
        t = self._lcd_text
        n = self._lcd_chars()
        if len(t) <= n:
            self.lcd.setText(t)
            return
        loop = t + f"   {styled()['sep'] if styled() else '***'}   "
        i = self._lcd_pos % len(loop)
        self.lcd.setText((loop[i:] + loop[:i])[:n])
        self._lcd_pos += 1

    def _set_view(self, view):
        # Always enforce visibility, even if the view didn't change, so the
        # spread can never be left with a hidden right viewer.
        if view != self.view:
            self.view_zoom[self.view] = self.left.zoom_state()
            self.view = view
            state = self.view_zoom[view]
            self.left.set_zoom_state(state, render=False)
            self.right.set_zoom_state(state, render=False)
        if view == "dual":
            if not self.right.isVisible():
                self.right.show()
                if self._dual_sizes and min(self._dual_sizes) > 100:
                    self.split.setSizes(self._dual_sizes)
                else:
                    self._even_split()
            elif self.isVisible() and min(self.split.sizes()) < 100:
                self._even_split()
        else:
            self._remember_split()
            self.right.hide()

    def _panes(self):
        return [self.left] + ([self.right] if self.view == "dual" else [])

    def _zoom_mode(self, mode):
        for p in self._panes():
            p.set_mode(mode)
        self.view_zoom[self.view] = (mode, self.left.ratio)

    def _zoom(self, factor):
        for p in self._panes():
            p.zoom_by(factor)
        self.view_zoom[self.view] = ("custom", self.left.ratio)

    def set_nav_mode(self, mode):
        if mode == self.nav_mode:
            return
        self.nav_mode = mode
        self.settings.setValue("nav_mode", mode)
        self.nav_buttons[mode].setChecked(True)
        self._scene_sel = None
        self.refresh()

    def _scene_keys_for_page(self, page):
        return [k for k in self._section_keys.get("Scenes", []) if k.split("\t")[2] == page]

    def _add_section(self, name, count):
        """Top-level, non-selectable section ('binder') that twirls open."""
        # Styled like a Finder/Mail sidebar heading: small, semibold, gray.
        it = QTreeWidgetItem([name, str(count)])
        it.setData(0, Qt.UserRole + 1, name)
        it.setData(0, Qt.UserRole + 2, count)
        it.setFlags(Qt.ItemIsEnabled)
        f = QFont(QApplication.font())
        f.setPointSize(max(9, f.pointSize() - 2))
        f.setWeight(QFont.DemiBold)
        gray = accent_color()
        if styled():
            f = QFont(styled()["heading_font"])
            f.setPointSize(10 if THEME["name"] == "retro" else 13)
            f.setBold(True)
            f.setLetterSpacing(QFont.AbsoluteSpacing, 1.5)
        it.setText(0, self._section_label(it))
        for col in (0, 1):
            it.setFont(col, f)
            it.setForeground(col, gray)
            it.setToolTip(col, "Click to open or close this binder")
        it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
        self.page_list.addTopLevelItem(it)
        self._section_keys[name] = []
        return it

    def _add_entry(self, section_item, key, label, tip=None, color=None, detail=""):
        child = QTreeWidgetItem([label, detail])
        child.setData(0, Qt.UserRole, key)
        child.setForeground(1, secondary_color())
        child.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
        if tip:
            child.setToolTip(0, tip)
            child.setToolTip(1, tip)
        if color:
            child.setForeground(0, QColor(color))
        section_item.addChild(child)
        self._key_items[key] = child
        self._section_keys[section_item.data(0, Qt.UserRole + 1)].append(key)

    @staticmethod
    def _section_label(item):
        name = item.data(0, Qt.UserRole + 1)
        return name.upper() if is_retro() else name

    def _remember_expanded(self, item, expanded):
        if item.parent() is None:
            item.setText(0, self._section_label(item))
        if item.parent() is None and not self._rebuilding:
            self.settings.setValue(f"section_open::{item.data(0, Qt.UserRole + 1)}",
                                   bool(expanded))

    def _section_open(self, name):
        v = self.settings.value(f"section_open::{name}")
        if v is None:
            return True
        return v in (True, "true", "True", 1, "1")

    # ---------------------------------------------------------- layout
    def _restore_layout(self):
        geo = self.settings.value("geometry")
        state = self.settings.value("windowState")
        sizes = self.settings.value("splitSizes")
        if geo:
            self.restoreGeometry(geo)
        if state:
            self.restoreState(state)
        else:
            QTimer.singleShot(0, self._default_dock_sizes)
        if sizes:
            try:
                sz = [int(x) for x in sizes]
                # Ignore a saved split where either viewer was collapsed.
                if len(sz) == 2 and min(sz) > 100:
                    self._dual_sizes = sz
                    self.split.setSizes(sz)
            except (TypeError, ValueError):
                pass

    def _default_dock_sizes(self):
        self.resizeDocks([self.pagesdock], [130], Qt.Horizontal)

    def reset_layout(self):
        self.pagesdock.show()
        self.logdock.hide()
        self.logdock.setFloating(True)
        self._default_dock_sizes()
        if self.view == "dual":
            self._even_split()
        else:
            self._dual_sizes = None   # spread opens evenly split next time

    def viewer_only(self):
        hide = self.pagesdock.isVisible() or self.logdock.isVisible()
        self.pagesdock.setVisible(not hide)
        if hide:
            self.logdock.hide()

    def closeEvent(self, ev):
        if self._watcher_bg is not None:
            self._watcher_bg.stop()
        if self.lib is not None:
            self.lib.release_lock()
        log.info("Quit")
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("windowState", self.saveState())
        if self._dual_sizes:
            self.settings.setValue("splitSizes", self._dual_sizes)
        super().closeEvent(ev)

    @property
    def order(self):
        return "day" if self.order_day.isChecked() else "slate"

    def _order_changed(self):
        self.settings.setValue("order", self.order)
        if self.current:
            self.goto(self.current)

    def _log(self, text):
        self.log.appendPlainText(text)

    # -------------------------------------------------------- library
    def _bring_to_front(self):
        self.show()
        self.raise_()
        self.activateWindow()
        QApplication.processEvents()

    def _first_run(self):
        self._bring_to_front()
        box = QMessageBox(self)
        box.setWindowTitle(APP)
        box.setText("No binder library is open.")
        box.setInformativeText("Create a new library for this show, or open an existing one.")
        new_btn = box.addButton("New Library…", QMessageBox.AcceptRole)
        open_btn = box.addButton("Open Library…", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is new_btn:
            self.new_library()
        elif box.clickedButton() is open_btn:
            self.choose_library()
        else:
            self.statusBar().showMessage("No library open. Binder ▸ New Library… or Open Library…")

    def new_library(self):
        """Name the show first (a plain Qt text box), then pick where the
        folder goes. The app creates the folder itself, so the macOS
        'New Folder' sheet isn't needed."""
        self._bring_to_front()
        name, ok = QInputDialog.getText(self, "New Library",
                                        "Show name (a folder with this name will be created):")
        name = (name or "").strip().replace("/", "-").replace(":", "-")
        if not ok or not name:
            return
        default_parent = self.settings.value(
            "library_parent", os.path.expanduser("~/Documents"))
        parent = QFileDialog.getExistingDirectory(
            self, f"Choose where to create the “{name}” library folder", default_parent)
        if not parent:
            return
        path = os.path.join(parent, name)
        if os.path.exists(path) and os.listdir(path) and \
                not os.path.exists(os.path.join(path, "library.json")):
            QMessageBox.warning(self, APP, f"“{path}” already exists and isn't a binder "
                                           "library. Choose another name or location.")
            return
        try:
            os.makedirs(path, exist_ok=True)
        except OSError as exc:
            QMessageBox.critical(self, APP, f"Couldn't create the folder:\n{exc}")
            return
        self.settings.setValue("library_parent", parent)
        self.open_library(path, role="admin")     # whoever creates a binder manages it

    def choose_library(self):
        self._bring_to_front()
        path = QFileDialog.getExistingDirectory(
            self, "Open an existing binder library folder",
            self.settings.value("library_parent", os.path.expanduser("~/Documents")))
        if path:
            if not os.path.exists(os.path.join(path, "library.json")) and os.listdir(path):
                if QMessageBox.question(
                        self, APP, f"“{os.path.basename(path)}” isn't a binder library yet "
                                   "and already contains files. Make it a library anyway?") \
                        != QMessageBox.Yes:
                    return
            self.open_library(path)
        elif self.lib is None:
            self.statusBar().showMessage("No library open. Binder ▸ New Library… or Open Library…")

    def _role_key(self, path):
        return f"role::{os.path.normpath(path)}"

    def _ask_role(self, path, holder=None):
        """Assistant Editor (admin, manages the binder) or Picture Editor
        (view only). Returns "admin", "viewer" or None (canceled)."""
        self._bring_to_front()
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Open “{os.path.basename(os.path.normpath(path))}”")
        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)
        head = QLabel(f"<b>How will you use the “{os.path.basename(os.path.normpath(path))}” "
                      "binder on this Mac?</b>")
        lay.addWidget(head)
        choice = {"role": None}

        def option(title, sub, role):
            b = QPushButton(f"{title}\n{sub}")
            b.setMinimumHeight(64)
            b.setStyleSheet("text-align: left; padding: 8px 12px;")
            b.clicked.connect(lambda: (choice.__setitem__("role", role), dlg.accept()))
            lay.addWidget(b)
            return b

        option("Assistant Editor  —  Admin Mode (Manage this Binder)",
               "Import the script supervisor's PDFs and keep the binder up to date.", "admin")
        option("Picture Editor  —  View this Binder",
               "Browse and search the binder. New pages appear automatically as they're filed.",
               "viewer")
        warn = QLabel("⚠  Only one person per project should manage the binder. If two "
                      "people manage the same binder at once, their changes can overwrite "
                      "each other.")
        warn.setWordWrap(True)
        warn.setStyleSheet("color: #b36b00;")
        lay.addWidget(warn)
        if holder:
            busy = QLabel(f"This binder is currently being managed on “{holder.get('host')}” "
                          f"(user {holder.get('user')}).")
            busy.setWordWrap(True)
            lay.addWidget(busy)
        note = QLabel("This choice is remembered for this binder on this Mac. "
                      "Change it any time: Binder ▸ Change Role for This Binder…")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {secondary_color().name()}; font-size: 11px;")
        lay.addWidget(note)
        btns = QDialogButtonBox(QDialogButtonBox.Cancel)
        btns.rejected.connect(dlg.reject)
        lay.addWidget(btns)
        dlg.exec()
        return choice["role"]

    def change_role(self):
        if self.lib:
            self.open_library(self.lib.root, ask_role=True)

    def open_library(self, path, role=None, ask_role=False):
        if role is None and not ask_role:
            role = self.settings.value(self._role_key(path))
        holder = None
        if role is None:
            try:
                holder = Library(path, readonly=True).lock_holder()
            except Exception:
                holder = None
            role = self._ask_role(path, holder)
            if role is None:
                return
        try:
            lib = Library(path, readonly=(role == "viewer"))
        except NewerLibraryError as exc:
            QMessageBox.warning(self, APP, str(exc))
            return
        except Exception as exc:
            log.exception("Could not open library %s", path)
            QMessageBox.critical(self, APP, f"Could not open library:\n{exc}")
            return
        if role == "admin":
            holder = lib.lock_holder()
            if holder:
                box = QMessageBox(self)
                box.setIcon(QMessageBox.Warning)
                box.setWindowTitle(APP)
                box.setText("This binder is already being managed on another Mac.")
                box.setInformativeText(
                    f"“{holder.get('host')}” (user {holder.get('user')}, since "
                    f"{holder.get('since', '?')}).\n\nOnly one person per project should "
                    "manage the binder; two managers can overwrite each other's changes.")
                view_btn = box.addButton("Open as Picture Editor (View)", QMessageBox.AcceptRole)
                anyway = box.addButton("Manage Anyway", QMessageBox.DestructiveRole)
                box.addButton(QMessageBox.Cancel)
                box.setDefaultButton(view_btn)
                box.exec()
                if box.clickedButton() is view_btn:
                    return self.open_library(path, role="viewer")
                if box.clickedButton() is not anyway:
                    return
                log.warning("Managing library despite lock held by %s", holder)
        if self.lib is not None:
            self.lib.release_lock()
        self.lib = lib
        self.role = role
        self.lib.take_lock()
        self.settings.setValue(self._role_key(path), role)
        log.info("Opened library %s as %s (%d items, %d imports)", path, role,
                 len(lib.items), len(lib.data["imports"]))
        if lib.recovered_from_backup:
            if role == "admin":
                log.warning("library.json was damaged; recovered from %s",
                            lib.recovered_from_backup)
                QMessageBox.warning(self, APP,
                                    "This library's index file was damaged and has been "
                                    f"restored from its most recent backup "
                                    f"({lib.recovered_from_backup}).\n\nThe last import may "
                                    "need to be repeated. The damaged file was kept in the "
                                    "library folder.")
            else:
                log.warning("Viewing from backup %s (index unreadable)", lib.recovered_from_backup)
        # A different library: don't carry the old library's current page over.
        self.current = None
        self.settings.setValue("library", path)
        self._apply_role()
        if role == "admin":
            QTimer.singleShot(200, self._reread_labels)
            QTimer.singleShot(400, self._offer_conform_repair)
        for d in self.watcher.directories():
            self.watcher.removePath(d)
        inbox = self.settings.value(f"inbox::{path}")
        if role == "admin" and inbox and os.path.isdir(inbox):
            self.watcher.addPath(inbox)
        self.refresh()

    def _apply_role(self):
        admin = self.role == "admin"
        for a in (self.act_import, self.act_sync, self.undo_action):
            a.setVisible(admin)
            a.setEnabled(admin)
        self.binder_actions["Set Inbox Folder…"].setEnabled(admin)
        self.binder_actions["Conform to Script Revision…"].setEnabled(admin)
        if not admin:
            self.undo_action.setEnabled(False)
        name = os.path.basename(os.path.normpath(self.lib.root))
        mode = "Admin" if admin else "View Only"
        self.setWindowTitle(f"{APP} {VERSION} — {name} ({mode})")
        if self._watcher_bg is not None:
            self._watcher_bg.stop()
            try:
                self._watcher_bg.event.disconnect(self._on_library_event)
            except (RuntimeError, TypeError):
                pass
            self._watcher_bg = None
        if not admin:
            self._watcher_bg = LibraryWatcher(self.lib.root, self.lib._loaded_mtime)
            self._watcher_bg.event.connect(self._on_library_event)
            self._watcher_bg.start()

    # Banner levels: "warn" (amber: something to check) and "info" (blue:
    # worth knowing, usually harmless). Everything about a page appears in
    # this one place, at the top of the viewer.
    BANNER_COLORS = {
        # level: (light bg, light border, light text, dark bg, dark border, dark text)
        "warn": ("#fff3cd", "#e0a800", "#5a4300", "#4a3a10", "#e0b14a", "#ffe9a8"),
        "info": ("#e3eefb", "#5b8fd1", "#1d3d63", "#1d2d44", "#5b8fd1", "#cfe3ff"),
    }

    def _style_banner(self, level="warn"):
        self.banner.setProperty("level", level)
        self.banner_icon.setText("⚠" if level == "warn" else "ℹ")
        if is_retro():
            self.banner.setStyleSheet("")      # Retro stylesheet handles both levels
            self.banner.style().unpolish(self.banner)
            self.banner.style().polish(self.banner)
            for w in self.banner.findChildren(QWidget):
                w.style().unpolish(w); w.style().polish(w)
            return
        dark = is_dark_ui()
        c = self.BANNER_COLORS[level]
        bg, border, fg = c[3:] if dark else c[:3]
        self.banner.setStyleSheet(
            f"QFrame#warnBanner {{ background: {bg}; border-bottom: 3px solid {border}; }}"
            f"QLabel {{ color: {fg}; background: transparent; }}"
            f"QLabel#warnIcon {{ font-size: 22px; font-weight: bold; }}"
            f"QToolButton {{ color: {fg}; font-weight: bold; }}")

    def _show_warnings(self, warnings, notes=()):
        self._banner_items = list(warnings)
        self._banner_notes = list(notes)
        self._banner_open = False
        self._render_banner()

    def _toggle_banner(self):
        self._banner_open = not self._banner_open
        self._render_banner()

    def _render_banner(self):
        warns, notes = self._banner_items, getattr(self, "_banner_notes", [])
        if not warns and not notes:
            self.banner.hide()
            return
        level = "warn" if warns else "info"
        self._style_banner(level)
        if warns:
            n = len(warns)
            head = f"<b>{'Warning' if n == 1 else f'{n} warnings'} on this page</b>"
            if notes:
                head += f"&nbsp;&nbsp;<span style='font-weight:normal'>+ {len(notes)} note" \
                        f"{'s' if len(notes) != 1 else ''}</span>"
            first, rest = warns[:1], warns[1:] + [f"Note: {x}" for x in notes]
        else:
            n = len(notes)
            head = f"<b>{'Note' if n == 1 else f'{n} notes'} on this page</b>"
            first, rest = notes[:1], notes[1:]
        shown = first + (rest if self._banner_open else [])
        body = "".join(f"<div style='margin-top:4px'>{w}</div>" for w in shown)
        self.banner_text.setText(head + body)
        self.banner_more.setVisible(bool(rest))
        self.banner_more.setText("Hide" if self._banner_open else f"Show all {len(first) + len(rest)}")
        self.banner.show()

    def _reread_labels(self):
        """One-time, silent: re-read line labels stored by an older version
        (e.g. stray marks read as labels before v0.9.18)."""
        if not self.lib or self.lib.readonly:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            changed = self.lib.reread_labels()
        except Exception:
            log.exception("reread_labels failed")
            changed = []
        try:
            reports = self.lib.reread_reports()
        except Exception:
            log.exception("reread_reports failed")
            reports = []
        finally:
            QApplication.restoreOverrideCursor()
        for line in reports:
            log.info("Re-read report: %s", line)
        if reports and not changed:
            self.refresh()
        if changed:
            for page, removed, added in changed:
                log.info("Re-read labels p.%s: removed %s, added %s", page, removed, added)
            self.refresh()
            self.statusBar().showMessage(
                f"Line labels re-read on {len(changed)} page"
                f"{'s' if len(changed) != 1 else ''} with this version's reader.", 8000)

    def _offer_conform_repair(self):
        """One-time fix for binders conformed by v0.9.15 or earlier, whose
        Conform could file a page away before the new-revision pages carrying
        all its scenes had arrived."""
        if not self.lib or self.lib.readonly:
            return
        try:
            restore, back = self.lib.plan_conform_repair()
        except Exception:
            log.exception("plan_conform_repair failed")
            return
        if not restore and not back:
            return
        pages = sorted({it["script_page"] for it in restore}, key=page_sort_key)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Put Back Pages Filed Away Too Early")
        box.setText(f"An earlier Conform filed away page{'s' if len(pages) != 1 else ''} "
                    f"{', '.join(pages)} before the new-revision pages for all of their "
                    "scenes had arrived.")
        box.setInformativeText(
            "Put them back, along with their facing sheets? This version only files a page "
            "away once every scene on it has arrived on new pages. ⌘Z undoes this.")
        box.setDetailedText("\n".join(
            [f"Put back p.{it['script_page']} ({it.get('title')})" for it in restore] +
            [f"Move {', '.join(f.get('slates', []))}: p.{f['script_page']} → p.{o}"
             for f, o in back]))
        ok = box.addButton("Put Back", QMessageBox.AcceptRole)
        box.addButton("Not Now", QMessageBox.RejectRole)
        box.setDefaultButton(ok)
        box.exec()
        if box.clickedButton() is ok:
            restore, back = self.lib.repair_conform()
            log.info("Conform repair: %d pages restored, %d facing sheets moved back",
                     len(restore), len(back))
            self.refresh()
            self.statusBar().showMessage(f"Put back {len(restore)} page(s) and "
                                         f"{len(back)} facing sheet(s).", 10000)

    def _redelivered_plans(self):
        if not self.lib or self.lib.readonly:
            return []
        try:
            return self.lib.plan_redelivered()
        except Exception:
            log.exception("plan_redelivered failed")
            return []

    def _offer_redelivered(self):
        """New copies of pages filed by hand earlier (e.g. a typed insert
        re-lined on a later day): offer to file them in the same place."""
        plans = self._redelivered_plans()
        if not plans:
            return
        lines = []
        for p in plans:
            lines.append(f"   p.{p['page']}  setups {', '.join(p['setups'])}")
        moves = {f["id"]: f for p in plans for f in p["facing"]}
        for f in moves.values():
            tgt = next(p["old"]["script_page"] for p in plans if f in p["facing"])
            lines.append(f"   facing sheet {', '.join(f.get('slates', []))}: "
                         f"p.{f['script_page']} → p.{tgt}")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle(APP)
        box.setText(f"{len(plans)} page(s) in Needs Filing are new copies of pages you "
                    "filed by hand earlier.")
        box.setInformativeText(
            "File them in the same place, replacing the earlier copies (kept in "
            "History)?\n\n" + "\n".join(lines) +
            "\n\nThe setups are the earlier copy's plus this delivery's slates for the "
            "same scene; a slate lined on only one of the pages is listed on both. "
            "Review One by One lets you change them. Undo reverts all of it.")
        ok = box.addButton("File Them", QMessageBox.AcceptRole)
        review = box.addButton("Review One by One", QMessageBox.ActionRole)
        box.addButton("Not Now", QMessageBox.RejectRole)
        box.setDefaultButton(ok)
        box.exec()
        if box.clickedButton() is ok:
            self.lib.apply_redelivered(plans)
            log.info("Filed %d re-delivered page(s): %s", len(plans),
                     ", ".join(p["page"] for p in plans))
            self.current = plans[0]["old"]["script_page"]
            self.refresh()
        elif box.clickedButton() is review:
            for p in plans:
                self._refile(self.lib.item(p["new"]["id"]), "lined")

    def _offer_conform_after_import(self):
        """New-revision pages just arrived and some older pages are now fully
        re-lined on them: ask straight away instead of leaving it to the log."""
        if not self.lib or self.lib.readonly:
            return
        try:
            newest, retire, moves, kept = self.lib.plan_conform()
        except Exception:
            log.exception("plan_conform failed")
            return
        if retire or moves:
            self.conform_dialog(after_import=True)

    def conform_dialog(self, after_import=False):
        if not self.lib or self.lib.readonly:
            return
        newest, retire, moves, kept = self.lib.plan_conform()
        if not retire and not moves:
            QMessageBox.information(
                self, APP,
                f"Nothing to conform. The binder's newest script revision is "
                f"{newest or 'unknown'}, and no older-color pages are fully re-lined on it yet.")
            return
        lines = [f"Newest script revision in the binder: {newest}", ""]
        if retire:
            lines.append("Retire these older-color lined pages (every setup on them is "
                         f"now lined on {newest} pages; kept in History):")
            for it in sorted(retire, key=lambda i: page_sort_key(i["script_page"])):
                lines.append(f"   p.{it['script_page']}  ({it.get('title')}, "
                             f"{', '.join(it.get('labels', []))})")
            lines.append("")
        if moves:
            lines.append("Move these facing sheets to the page where their setups now start:")
            for f, t in sorted(moves, key=lambda m: page_sort_key(m[1])):
                lines.append(f"   {', '.join(f.get('slates', []))}:  p.{f['script_page']} → p.{t}")
            lines.append("")
        if kept:
            lines.append(f"{len(kept)} older-color lined sheet(s) aren't fully re-lined on "
                         f"{newest} yet and stay as they are.")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Conform to Script Revision")
        if after_import:
            box.setText(f"New {newest} pages have arrived.")
            box.setInformativeText(
                f"{len(retire)} older-color page(s) are now fully re-lined on {newest} pages, "
                f"and {len(moves)} facing sheet(s) belong on new pages.\n\n"
                f"Conform the binder to {newest} now? Click “Show Details…” to see exactly "
                "what changes. It can be undone with ⌘Z, or done later from "
                "Binder ▸ Conform to Script Revision…")
            apply_btn = box.addButton("Conform Now", QMessageBox.AcceptRole)
            box.addButton("Not Now", QMessageBox.RejectRole)
        else:
            box.setText(f"Conform the binder to {newest}?")
            box.setInformativeText("This can be undone with ⌘Z. Moved sheets can also be put "
                                   "back with right-click ▸ Return to original page.")
            apply_btn = box.addButton("Conform", QMessageBox.AcceptRole)
            box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(apply_btn)
        box.setDetailedText("\n".join(lines))
        box.exec()
        if box.clickedButton() is not apply_btn:
            return
        newest, retire, moves, _ = self.lib.conform()
        log.info("Conformed to %s: %d sheets retired, %d facing moved", newest,
                 len(retire), len(moves))
        self._log("\n".join(lines))
        self.refresh()
        self.statusBar().showMessage(f"Conformed to {newest}: {len(retire)} page(s) retired, "
                                     f"{len(moves)} facing sheet(s) moved.", 10000)

    def _on_library_event(self, msg):
        """UI thread: act on what the background watcher found."""
        if not self.lib or not self.lib.readonly:
            return
        root, msg = msg[0], msg[1:]
        if os.path.abspath(root) != os.path.abspath(self.lib.root):
            return
        kind = msg[0]
        if kind == "unavailable":
            log.warning("Library unavailable: %s", self.lib.root)
            self.statusBar().showMessage("Library not available (shared storage "
                                         "disconnected?) — retrying…")
        elif kind == "available":
            log.info("Library available again")
            self.statusBar().showMessage("Library available again.", 5000)
        elif kind == "newer":
            QMessageBox.warning(self, APP, msg[1])
        elif kind == "data":
            new = self.lib.apply_snapshot(msg[1], msg[2])
            self.refresh()
            names = ", ".join(os.path.splitext(i["file"])[0] for i in new)
            text = f"Binder updated: {names}" if new else "Binder updated."
            log.info(text)
            self.statusBar().showMessage(text, 15000)

    def reveal_library(self):
        if self.lib:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.lib.root))

    def choose_inbox(self):
        if not self.lib:
            return
        path = QFileDialog.getExistingDirectory(
            self, "Folder where daily script supervisor PDFs are saved")
        if path:
            self.settings.setValue(f"inbox::{self.lib.root}", path)
            for d in self.watcher.directories():
                self.watcher.removePath(d)
            self.watcher.addPath(path)
            self.sync_inbox()

    def _inbox_changed(self, _path):
        self._inbox_timer.start()

    def sync_inbox(self):
        if not self.lib or self.lib.readonly:
            return
        inbox = self.settings.value(f"inbox::{self.lib.root}")
        if not inbox or not os.path.isdir(inbox):
            self.statusBar().showMessage("No inbox folder set (Binder ▸ Set Inbox Folder…)", 5000)
            return
        pdfs = sorted(os.path.join(inbox, f) for f in os.listdir(inbox)
                      if f.lower().endswith(".pdf") and not f.startswith("."))
        ready, waiting = [], False
        for p in pdfs:
            try:
                st = os.stat(p)
            except OSError:
                continue                  # moved or deleted since the listing
            size = st.st_size
            # A file that failed to import isn't retried on every inbox change,
            # only once it has been replaced (new size or modification time).
            if self._failed_imports.get(p) == (size, st.st_mtime_ns):
                continue
            # Only import files whose size is stable between two checks
            # (i.e. not still being copied or downloaded).
            if self._pending_sizes.get(p) == size:
                ready.append(p)
            else:
                self._pending_sizes[p] = size
                waiting = True
        if ready:
            self._import(ready)
        if waiting:
            self._inbox_timer.start()

    # ------------------------------------------------------------ import
    def import_dialog(self):
        if not self.lib:
            return self.choose_library()
        if self.lib.readonly:
            return
        files, _ = QFileDialog.getOpenFileNames(self, "Import script supervisor PDFs",
                                                "", "PDF files (*.pdf)")
        if files:
            self._import(sorted(files))

    def _import(self, files):
        notable, attention = [], False
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for n, f in enumerate(files, 1):
                self.statusBar().showMessage(
                    f"Filing {os.path.basename(f)}"
                    + (f"  ({n} of {len(files)})" if len(files) > 1 else "") + "…")
                QApplication.processEvents()
                try:
                    rep = self.lib.import_pdf(f)
                except Exception as exc:
                    try:
                        st = os.stat(f)
                        self._failed_imports[f] = (st.st_size, st.st_mtime_ns)
                    except OSError:
                        pass
                    log.exception("Import failed: %s", f)
                    self._log(f"{os.path.basename(f)}: IMPORT FAILED: {exc}")
                    notable.append(f"{os.path.basename(f)} failed to import.")
                    attention = True
                    continue
                log.info("Imported %s: %d pages, %d replaced, %d warnings%s", f, rep.pages,
                         len(rep.superseded), len(rep.warnings),
                         " (duplicate, skipped)" if rep.skipped_duplicate else "")
                self._log(rep.summary() + "\n")
                if rep.skipped_duplicate:
                    notable.append(f"{rep.filename}: already imported")
                    continue
                n_unf = sum(1 for k, _, _ in rep.added if k == "UNFILED")
                msg = f"{rep.filename}: {rep.pages} pages filed"
                if rep.superseded:
                    msg += f", {len(rep.superseded)} replaced"
                if n_unf:
                    msg += f", {n_unf} UNFILED"
                if rep.warnings:
                    msg += f", {len(rep.warnings)} warning(s)"
                if n_unf or rep.warnings:
                    attention = True
                notable.append(msg)
        finally:
            QApplication.restoreOverrideCursor()
        self.refresh()
        self._offer_redelivered()
        self._offer_conform_after_import()
        if notable:
            # The log opens only when something needs a look; otherwise the
            # summary goes to the status bar (⌘2 opens the log).
            if attention:
                self.logdock.show()
            self.statusBar().showMessage(" | ".join(notable) + "   (⌘2: import log)", 15000)

    # ---------------------------------------------------------- display
    def refresh(self):
        if not self.lib:
            return
        self._update_undo()
        if getattr(self, "_adv", None) is not None and self._adv.isVisible():
            self._adv.reload()
        keep = self.current
        self._rebuilding = True
        self.page_list.blockSignals(True)
        self.page_list.clear()
        self._key_items, self._section_keys = {}, {}
        sections = []
        script_pages = self.lib.script_pages()
        scene_mode = self.nav_mode == "scenes"
        if scene_mode:
            scenes = self.lib.scene_index()
            if scenes:
                sec = self._add_section("Scenes", len(scenes))
                sections.append(sec)
            for sc, pg, head, omitted in scenes:
                tip = (f"Scene {sc}: {head or '(heading not delivered yet)'}\n"
                       f"Starts on script page {pg}")
                self._add_entry(sec, f"{SCENE}\t{sc}\t{pg}", sc, tip,
                                color=secondary_color().name() if omitted else None,
                                detail=("no script page" if pg.startswith("SC ") else f"p.{pg}")
                                + (" · omitted" if omitted else ""))
            script_pages = []          # pages aren't listed in scene mode
        elif script_pages:
            sec = self._add_section("Lined Script", len(script_pages))
            sections.append(sec)
        for p in script_pages:
            n = len(self.lib.facing_for(p))
            n_lined = len(self.lib.lined_sheets(p))
            warn = bool(self.lib.page_warnings(p))
            if n:
                detail = f"{n} facing"
            else:
                src = sorted({f["script_page"] for f in self.lib.carried_facing(p)},
                             key=page_sort_key)
                if src:
                    detail = f"cont. ← {src[0]}"
                elif n_lined and not self.lib.lined_labels(p):
                    detail = "unlined"
                else:
                    detail = "cont."
            n_prev = len(self.lib.previous_drafts(p))
            if n_lined - n_prev > 1:
                detail += f" · +{n_lined - n_prev - 1}"
            if n_prev:
                detail += " · prev draft"
            if not n_lined:
                detail += " · no lined"
            label = f"{p}  ⚠" if warn else p
            tip = (f"Script page {p}: {n} facing sheet{'s' if n != 1 else ''}"
                   f"{'' if n else ' (lines continue from an earlier page)'}, "
                   f"{n_lined} lined sheet{'s' if n_lined != 1 else ''}"
                   f"{' (no lined page yet)' if not n_lined else ''}"
                   f"{'. Has warnings.' if warn else ''}")
            self._add_entry(sec, p, label, tip, detail=detail)
        for group in self.lib.report_groups():
            days = self.lib.report_days(group)
            sec = self._add_section(group, len(days))
            sections.append(sec)
            for day, unit in days:
                n = len(self.lib.reports_for(day, unit, group))
                name, detail = self.lib.report_label(day, unit, group)
                self._add_entry(sec, f"{REPORT}\t{group}\t{day or ''}\t{unit or ''}",
                                name, f"{group}: {name} {detail}, {n} page(s)".replace("  ", " "),
                                detail=detail)
        unf = self.lib.unfiled()
        if unf:
            sec = self._add_section("Needs Filing", len(unf))
            sections.append(sec)
            self._add_entry(sec, UNFILED, "Unfiled pages", color="#c0392b", detail=str(len(unf)))
        for sec in sections:
            sec.setExpanded(self._section_open(sec.data(0, Qt.UserRole + 1)))
            sec.setText(0, self._section_label(sec))
        self.page_list.blockSignals(False)
        self._rebuilding = False
        pages = [k for keys in self._section_keys.values() for k in keys]
        if keep in pages:
            target = keep
        elif scene_mode and keep and not str(keep).startswith((REPORT, UNFILED)):
            # keep is a script page: stay on the selected scene if it's still on
            # that page, else the first scene starting there.
            same = self._scene_keys_for_page(keep)
            target = (self._scene_sel if self._scene_sel in same
                      else (same[0] if same else (pages[0] if pages else None)))
        else:
            target = pages[0] if pages else None
        if target:
            self.goto(target)
        else:
            # Empty library: clear everything left over from the previous one.
            self.current = None
            self._set_view("dual")
            self.left.set_title("Facing")
            self.right.set_title("Lined")
            self.left.set_pages([], "Import a script supervisor PDF to begin (⌘I).")
            self.right.set_pages([])
            self.warn.setText(""); self.warn.hide(); self._show_warnings([])
            self._update_lcd()

    def _list_changed(self, cur, _prev):
        if cur and cur.data(0, Qt.UserRole):
            self.goto(cur.data(0, Qt.UserRole), from_list=True)

    def goto(self, page, from_list=False):
        scene_key = None
        if isinstance(page, str) and page.startswith(SCENE):
            scene_key, page = page, page.split("\t")[2]
        elif (self.nav_mode == "scenes" and isinstance(page, str)
              and not page.startswith((REPORT, UNFILED))):
            # A page reached by search etc.: highlight the first scene on it.
            same = self._scene_keys_for_page(page)
            scene_key = self._scene_sel if self._scene_sel in same else (same[0] if same else None)
        self._scene_sel = scene_key
        self._goto_impl(page, from_list)
        if scene_key and not from_list:
            it = self._key_items.get(scene_key)
            if it is not None:
                self.page_list.blockSignals(True)
                if it.parent() is not None and not it.parent().isExpanded():
                    it.parent().setExpanded(True)
                self.page_list.setCurrentItem(it)
                self.page_list.scrollToItem(it)
                self.page_list.blockSignals(False)
        self._update_lcd()

    def _goto_impl(self, page, from_list=False):
        self.current = page
        if not from_list:
            it = self._key_items.get(page)
            if it is not None:
                self.page_list.blockSignals(True)
                if it.parent() is not None and not it.parent().isExpanded():
                    it.parent().setExpanded(True)  # e.g. a search hit in a closed binder
                self.page_list.setCurrentItem(it)
                self.page_list.scrollToItem(it)
                self.page_list.blockSignals(False)
        if isinstance(page, str) and page.startswith(REPORT):
            # Reports are read one at a time: single full-width pane.
            _, group, day, unit = page.split("\t")
            pages = self.lib.reports_for(day or None, unit or None, group)
            self._set_view("single")
            name, detail = self.lib.report_label(day or None, unit or None, group)
            self.left.set_title(f"{group} — {name} {detail}".rstrip())
            ws = [PageWidget(it, f"{it.get('report_type') or ''}{' (REVISED)' if it.get('revised') else ''}"
                                f" · page {i + 1} of {len(pages)}", self)
                  for i, it in enumerate(pages)]
            self.left.set_pages(ws)
            self.right.set_pages([])
            self.warn.setText(""); self.warn.hide(); self._show_warnings([])
            return
        self._set_view("dual")
        if page == UNFILED:
            self.left.set_title("Unfiled pages")
            self.right.set_title("")
            ws = [PageWidget(it, f"Source page {it['source_index'] + 1} of "
                                 f"{os.path.basename(it['source_file'])} — right-click to file",
                             self) for it in self.lib.unfiled()]
            self.left.set_pages(ws)
            self.right.set_pages([])
            self.warn.setText(""); self.warn.hide(); self._show_warnings([])
            return
        facing = self.lib.facing_for(page, self.order)
        lined = self.lib.lined_sheets(page)
        # Continuation page: show the earlier pages' facing sheets whose
        # setups run onto this page, clearly marked as carried over.
        carried = [] if facing else self.lib.carried_facing(page, self.order)
        order_txt = "slate" if self.order == "slate" else "shoot-day"
        if carried:
            src = sorted({f["script_page"] for f in carried}, key=page_sort_key)
            self.left.set_title(f"Facing — script page {page} · continued, carried from "
                                f"p.{', p.'.join(src)} ({len(carried)} sheet"
                                f"{'' if len(carried) == 1 else 's'})")
        else:
            self.left.set_title(f"Facing — script page {page} ({len(facing)} sheet"
                                f"{'' if len(facing) == 1 else 's'}, {order_txt} order)")
        n_prev = sum(1 for l in lined if l.get("prev_pagination"))
        self.right.set_title(f"Lined — script page {page}"
                             + (f" ({len(lined) - n_prev} sheets)" if len(lined) - n_prev > 1 else "")
                             + (f" · + previous draft behind, scroll down" if n_prev else ""))
        fw = []
        for f in facing or carried:
            days = ", ".join(f.get("shoot_days") or ([f["shoot_day"]] if f.get("shoot_day") else ["?"]))
            cap = (f"{days} · slates {', '.join(f.get('slates', []))}"
                   f" · sheet {f.get('sheet_index')}/{f.get('sheet_count')}"
                   f" · printed {f.get('date') or '?'}")
            if f.get("unit"):
                cap += f" · {f['unit']}"
            if f.get("supervisor"):
                cap += f" · {f['supervisor']}"
            if carried:
                cap = f"↩ from p.{f['script_page']} · " + cap
            elif f.get("conformed") and f.get("filed_from"):
                cap = (f"moved from p.{f['filed_from']['script_page']} "
                       f"({f['conformed']}) · " + cap)
            fw.append(PageWidget(f, cap, self))
        if lined and not self.lib.lined_labels(page):
            empty_msg = ("No setups are lined on this page. Script supervisors include "
                         "the pages of scenes they've covered, lined or not.")
        else:
            empty_msg = "No facing sheet for this page."
        self.left.set_pages(fw, empty_msg)
        imports = {i["seq"]: i for i in self.lib.data["imports"]}
        lw = []
        for l in lined:
            tag = f"({l['overflow']}) · " if l.get("overflow") else ""
            if l.get("prev_pagination"):
                from linedbinder.library import revision_of
                waiting = dict((x["id"], w) for x, w in self.lib.previous_drafts(page))
                rev = revision_of(l.get("title")) or "EARLIER"
                tag = (f"▼ PREVIOUS DRAFT ({rev}) — kept behind the new page until its "
                       f"lines for {', '.join(waiting.get(l['id'], [])) or '—'} are re-lined · "
                       + tag)
            cap = (f"{tag}{l.get('title') or ''} · from "
                   f"{imports.get(l['import_seq'], {}).get('file', '?')}")
            lw.append(PageWidget(l, cap, self))
        self.right.set_pages(lw, "No lined page filed for this page yet.")
        self._show_warnings(self.lib.page_warnings(page), self.lib.page_notes(page))
        self.warn.hide()          # notes now live in the banner

    def _nav(self, step):
        """Previous/next within the current section (binder)."""
        if not self.current:
            return
        if self._scene_sel:
            keys = self._section_keys.get("Scenes", [])
            if self._scene_sel in keys:
                i = keys.index(self._scene_sel) + step
                if 0 <= i < len(keys):
                    self.goto(keys[i])
                return
        for keys in self._section_keys.values():
            if self.current in keys:
                i = keys.index(self.current) + step
                if 0 <= i < len(keys):
                    self.goto(keys[i])
                return

    def prev_page(self):
        self._nav(-1)

    def next_page(self):
        self._nav(+1)

    def show_advanced_search(self, **fields):
        if not self.lib:
            return
        if getattr(self, "_adv", None) is None:
            self._adv = AdvancedSearchDialog(self)
        else:
            self._adv.reload()
        if fields:
            self._adv.set_fields(**fields)
        self._adv.show()
        self._adv.raise_()
        self._adv.activateWindow()

    def do_search(self):
        if not self.lib:
            return
        q = self.search.text()
        import re as _re
        if _re.search(r"\b(loc|location|char|character|kw|ie|time):", q, _re.I):
            # "loc:ray's house char:gene kw:phone" -> advanced search
            parts = dict((k.lower(), v.strip()) for k, v in _re.findall(
                r"\b(loc|location|char|character|kw|ie|time):\s*(.*?)(?=\s+\b(?:loc|location|char|"
                r"character|kw|ie|time):|$)", q, _re.I))
            self.show_advanced_search(
                location=parts.get("loc", parts.get("location", "")),
                character=parts.get("char", parts.get("character", "")).upper(),
                keywords=parts.get("kw", ""), ie=parts.get("ie", "").upper(),
                time=parts.get("time", "").upper())
            return
        results = self.lib.find(q)
        pages = list(dict.fromkeys(p for p, _ in results))
        if not results:
            self.statusBar().showMessage(f"No match for “{q}”.", 4000)
            return
        if len(pages) == 1:
            self.goto(pages[0])
            self.statusBar().showMessage(results[0][1], 4000)
            return
        menu = QMenu(self)
        for p, d in results:
            a = menu.addAction(f"p.{p} — {d}")
            a.triggered.connect(lambda _=False, p=p: self.goto(p))
        menu.exec(self.search.mapToGlobal(self.search.rect().bottomLeft()))

    def show_readme(self):
        # Bundled with the .app (PyInstaller puts data under sys._MEIPASS);
        # next to app.py when run from source.
        base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(base, "README_APP.txt")
        if os.path.exists(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))
        else:
            QMessageBox.information(self, APP, "The Read Me file isn't included in this copy.")

    def report_problem(self, prefill=""):
        """Help ▸ Report a Problem…: one zip on the Desktop with a description,
        the error log and the binder's index. A screenshot, script text and
        source PDFs only if the user ticks them."""
        from PySide6.QtWidgets import QCheckBox, QTextEdit
        from PySide6.QtCore import QBuffer, QByteArray as _QBA, QIODevice
        from linedbinder.report import make_report
        shot = self.grab()                      # before the dialog covers the window
        dlg = QDialog(self)
        from linedbinder.build_info import PUBLIC_BUILD
        dlg.setWindowTitle("Save Diagnostic Report" if PUBLIC_BUILD else "Report a Problem")
        dlg.resize(560, 520)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("<b>What happened?</b> What were you doing, what did you expect, "
                             "and what did you see instead? Page or slate numbers help."))
        text = QTextEdit()
        text.setPlainText(prefill)
        lay.addWidget(text, 1)
        lay.addWidget(QLabel("<b>Include:</b>"))
        c_log = QCheckBox("Error log: what the app did, with file and folder names "
                          "(recommended)"); c_log.setChecked(True)
        c_shot = QCheckBox("Screenshot of the Lined Binder window: shows whatever is on "
                           "screen, which can include script pages (confidential)")
        c_shot.setChecked(False)
        c_idx = QCheckBox("Binder structure: page numbers, slates, days, file names and "
                          "the script's title (recommended; no script text)")
        c_idx.setChecked(self.lib is not None)
        c_txt = QCheckBox("Script text extracted from the lined pages (confidential)")
        c_pdf = QCheckBox("The original script supervisor PDFs (confidential, larger)")
        for c in (c_log, c_shot, c_idx, c_txt, c_pdf):
            lay.addWidget(c)
        for c in (c_idx, c_txt, c_pdf):
            c.setEnabled(self.lib is not None)
        c_txt.setEnabled(False)
        c_idx.toggled.connect(lambda on: (c_txt.setEnabled(on and self.lib is not None),
                                          c_txt.setChecked(c_txt.isChecked() and on)))
        c_idx.toggled.emit(c_idx.isChecked())
        note = QLabel(
            "The report is saved as a zip file on your Desktop. Nothing is sent anywhere. "
            "Lined Binder is free and unsupported, so there is no one to send it to by "
            "default: it's for your own records, or for someone helping you. "
            "Only tick the confidential options if the production allows it, and review "
            "the zip before sharing it."
            if PUBLIC_BUILD else
            "The report is saved as a zip file on your Desktop. Nothing is sent "
            "automatically: email or AirDrop it to whoever asked you to test. "
            "Only tick the confidential options if the production allows it, and review "
            "the zip before sharing it.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {secondary_color().name()}; font-size: 11px;")
        lay.addWidget(note)
        btns = QDialogButtonBox(QDialogButtonBox.Cancel)
        btns.addButton("Create Report", QDialogButtonBox.AcceptRole)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        lay.addWidget(btns)
        if dlg.exec() != QDialog.Accepted:
            return
        png = None
        if c_shot.isChecked():
            ba = _QBA(); buf = QBuffer(ba); buf.open(QIODevice.WriteOnly)
            shot.save(buf, "PNG"); png = bytes(ba)
        desktop = os.path.expanduser("~/Desktop")
        out_dir = desktop if os.path.isdir(desktop) else os.path.expanduser("~")
        try:
            path = make_report(
                out_dir, text.toPlainText(), lib=self.lib,
                log_file=LOG_FILE if c_log.isChecked() else None, screenshot_png=png,
                include_index=c_idx.isChecked(), include_text=c_txt.isChecked(),
                include_pdfs=c_pdf.isChecked(),
                context={"Theme": THEME_LABELS[THEME["name"]],
                         "Current page": self.current or "-",
                         "View": f"{self.view}, list by {self.nav_mode}"})
        except Exception as exc:
            log.exception("Could not create problem report")
            QMessageBox.critical(self, APP, f"Couldn't create the report:\n{exc}")
            return
        log.info("Problem report created: %s", path)
        reveal_in_finder(path)
        QMessageBox.information(self, APP, f"Report saved to your Desktop:\n"
                                f"{os.path.basename(path)}\n\nPlease email or AirDrop it.")

    def show_about(self):
        from PySide6 import __version__ as pyside_version
        lib = self.lib.root if self.lib else "none open"
        box = QMessageBox(self)
        box.setWindowTitle(f"About {APP}")
        box.setIconPixmap(self.windowIcon().pixmap(64, 64))
        box.setTextFormat(Qt.RichText)
        box.setTextInteractionFlags(Qt.TextBrowserInteraction)
        box.setText(
            f"<b>{APP}</b> {VERSION}<br><br>"
            f"Theme: {THEME_LABELS[THEME['name']]}<br>"
            f"Library: {lib}<br>"
            f"Error log: {LOG_FILE}<br><br>"
            f"macOS {platform.mac_ver()[0] or '?'} · {platform.machine()} · "
            f"Python {platform.python_version()} · Qt {pyside_version}<br><br>"
            "Runs entirely on this Mac: Lined Binder makes no network connections.<br>"
            "Free software (MIT license), provided as is, without warranty or support. "
            "Includes Qt (LGPL-3.0), pypdf and NumPy (BSD); see THIRD_PARTY_NOTICES.<br>"
            "When reporting a problem, include this version number and the error log.")
        for lab in box.findChildren(QLabel):
            lab.setOpenExternalLinks(True)
        box.exec()

    # ------------------------------------------------------------- undo
    def _update_undo(self):
        if self.lib and self.lib.readonly:
            self.undo_action.setEnabled(False)
            return
        label = self.lib.undo_label() if self.lib else None
        self.undo_action.setEnabled(bool(label))
        base = "UNDO" if is_retro() else "Undo"
        self.undo_action.setText(base)
        self.undo_action.setToolTip(f"Undo {label}  ⌘Z" if label else "Nothing to undo")

    def do_undo(self):
        if not self.lib or self.lib.readonly:
            return
        label = self.lib.undo()
        if label:
            self.statusBar().showMessage(f"Undid: {label}", 6000)
            self._log(f"Undid: {label}")
        self.refresh()

    def _return_to_original(self, item):
        page = item["filed_from"]["script_page"]
        if self.lib.return_to_original(item["id"]):
            self.current = page
            self.refresh()
            self.statusBar().showMessage(f"Returned to p.{page}", 6000)

    # ------------------------------------------------ manual corrections
    def page_context_menu(self, item, pos):
        menu = QMenu(self)
        if self.lib.readonly:
            if item.get("script_page"):
                menu.addAction("History for this page…",
                               lambda: HistoryDialog(self, item["script_page"]).exec())
            menu.addAction("Open in Preview",
                           lambda: QDesktopServices.openUrl(
                               QUrl.fromLocalFile(self.lib.page_path(item))))
            menu.exec(pos)
            return
        orig = (item.get("filed_from") or {}).get("script_page")
        if orig:
            menu.addAction(f"Return to original page (p.{orig})",
                           lambda: self._return_to_original(item))
            menu.addSeparator()
        menu.addAction("File as facing sheet for page…",
                       lambda: self._refile(item, "facing"))
        menu.addAction("File as lined page for page…",
                       lambda: self._refile(item, "lined"))
        if item.get("kind") == "lined" and item.get("script_page"):
            menu.addAction("Set Lined Setups…", lambda: self._set_setups(item))
        menu.addSeparator()
        if item.get("script_page"):
            menu.addAction("History for this page…",
                           lambda: HistoryDialog(self, item["script_page"]).exec())
        menu.addAction("Open in Preview",
                       lambda: QDesktopServices.openUrl(
                           QUrl.fromLocalFile(self.lib.page_path(item))))
        menu.addAction("Show original delivery in Finder",
                       lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(
                           os.path.dirname(os.path.join(self.lib.root, item["source_file"])))))
        menu.addSeparator()
        menu.addAction("Remove from binder (kept in history)", lambda: self._hide(item))
        menu.exec(pos)

    def _refile(self, item, kind):
        if kind == "lined":
            plan = next((p for p in self._redelivered_plans()
                         if p["new"]["id"] == item["id"]), None)
            dlg = SetupsDialog(self, item, ask_page=True, preset=plan)
            if dlg.exec() != QDialog.Accepted:
                return
            page, setups = dlg.result_values()
            if plan and page.upper() == plan["page"].upper():
                plan = dict(plan, setups=setups or plan["setups"])
                self.lib.apply_redelivered([plan])
            else:
                self.lib.refile(item["id"], page, kind, setups=setups)
            self.current = self.lib.item(item["id"])["script_page"]
            self.refresh()
            return
        page, ok = QInputDialog.getText(self, "File page", "Script page number:",
                                        text=item.get("script_page") or "")
        if ok and page.strip():
            self.lib.refile(item["id"], page, kind)
            self.current = self.lib.item(item["id"])["script_page"]
            self.refresh()

    def _set_setups(self, item):
        dlg = SetupsDialog(self, item, ask_page=False)
        if dlg.exec() != QDialog.Accepted:
            return
        _page, setups = dlg.result_values()
        if setups is not None:
            self.lib.set_setups(item["id"], setups)
            self.refresh()

    def _hide(self, item):
        if QMessageBox.question(self, APP, "Remove this page from the binder? "
                                "It stays in the library history and can be restored.") \
                == QMessageBox.Yes:
            self.lib.hide(item["id"])
            self.refresh()

    def show_history(self):
        if (self.lib and self.current and self.current != UNFILED
                and not self.current.startswith(REPORT)):
            HistoryDialog(self, self.current).exec()

    # ------------------------------------------------------------- export
    def export_dialog(self):
        if not self.lib:
            return
        from PySide6.QtWidgets import QCheckBox
        dlg = QDialog(self)
        dlg.setWindowTitle("Export Collated PDF")
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("Export every script page as facing/lined spreads."))
        cover = QCheckBox("Start with a cover page")
        cover.setChecked(self.settings.value("export_cover", "true") in (True, "true"))
        cover.setToolTip("Needed for macOS Preview: its Two Pages view shows page 1 "
                         "on its own, which would put lined pages on the left.")
        repeat = QCheckBox("Repeat the lined page beside every facing sheet")
        repeat.setChecked(self.settings.value("export_repeat", "false") in (True, "true"))
        repeat.setToolTip("On: every spread shows its lined page (best on screen).\n"
                          "Off: extra facing sheets face a blank page (best for printing).")
        note = QLabel("Preview: View ▸ Two Pages. Keep the cover page on for Preview.")
        note.setStyleSheet(f"color: {secondary_color().name()}; font-size: 11px;")
        for wdg in (cover, repeat, note):
            lay.addWidget(wdg)
        btns = QDialogButtonBox(QDialogButtonBox.Cancel)
        btns.addButton("Export…", QDialogButtonBox.AcceptRole)
        btns.accepted.connect(dlg.accept)
        btns.rejected.connect(dlg.reject)
        lay.addWidget(btns)
        if dlg.exec() != QDialog.Accepted:
            return
        self.settings.setValue("export_cover", cover.isChecked())
        self.settings.setValue("export_repeat", repeat.isChecked())
        name = os.path.basename(os.path.normpath(self.lib.root))
        path, _ = QFileDialog.getSaveFileName(self, "Export collated binder PDF",
                                              f"{name}_Lined_Binder.pdf", "PDF (*.pdf)")
        if not path:
            return
        cover_path = self._make_cover(name) if cover.isChecked() else None
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.lib.export_collated(path, repeat_lined=repeat.isChecked(),
                                     order=self.order, cover_pdf=cover_path)
        except Exception as exc:
            log.exception("Export failed")
            QMessageBox.critical(self, APP, f"Export failed:\n{exc}")
            return
        finally:
            QApplication.restoreOverrideCursor()
            if cover_path:
                try:
                    os.remove(cover_path)
                except OSError:
                    pass
        log.info("Exported %s (cover=%s, repeat=%s)", path, cover.isChecked(),
                 repeat.isChecked())
        self.statusBar().showMessage(f"Exported {path}", 10000)

    def _make_cover(self, show):
        """One-page cover drawn with Qt: show name, export date, page count."""
        import datetime
        import tempfile
        from PySide6.QtGui import QPdfWriter, QPageSize
        from PySide6.QtCore import QRect
        fd, path = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        pw = QPdfWriter(path)
        pw.setPageSize(QPageSize(QPageSize.Letter))
        pw.setResolution(144)
        p = QPainter(pw)
        r = p.viewport()
        def text(y, size, s, bold=False):
            f = QFont("Helvetica", size)
            f.setBold(bold)
            p.setFont(f)
            p.drawText(QRect(0, int(r.height() * y), r.width(), 200), Qt.AlignHCenter, s)
        text(0.32, 30, show, bold=True)
        text(0.40, 16, "Lined Script — Facing Pages & Lined Pages")
        text(0.46, 12, f"{len(self.lib.script_pages())} script pages · exported "
                       f"{datetime.date.today():%B %-d, %Y}")
        text(0.90, 9, f"{APP} {VERSION}")
        p.end()
        return path

def main():
    setup_logging()
    log.info("Starting %s %s (Python %s, %s %s)", APP, VERSION, platform.python_version(),
             platform.system(), platform.mac_ver()[0])
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setApplicationVersion(VERSION)
    install_excepthook()
    # Dock icon when running from Terminal (a built .app uses its .icns).
    icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "resources", "icon_1024.png")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    w = MainWindow()
    # Also on quit paths that skip the window's close event (e.g. logging out)
    app.aboutToQuit.connect(lambda: w.lib.release_lock() if w.lib is not None else None)
    w.show()
    w.raise_()
    w.activateWindow()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
