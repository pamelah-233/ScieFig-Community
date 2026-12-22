"""Native application integration and presentation, separate from analysis UI."""
from pathlib import Path
import re
import sys

from PyQt6.QtCore import QEvent, QObject, QTimer
from PyQt6.QtGui import QColor, QFontDatabase, QPalette
from PyQt6.QtWidgets import QApplication, QAbstractItemView, QAbstractScrollArea, QHeaderView, QTableView


MACOS_COLORS = {
    '#16130f': '#161412', '#221d17': '#1f1b17', '#221e18': '#201c18',
    '#211c17': '#171411', '#1c1712': '#1b1714', '#2c2620': '#29241f',
    '#342d25': '#322b24', '#38302a': '#38302a', '#38322a': '#38302a',
    '#4a3f36': '#463c33', '#44372c': '#463c33', '#4a3a2d': '#463c33',
    '#39291f': '#3a2920', '#39281f': '#3a2920', '#30271f': '#2f2721',
    '#f0eae2': '#f0eae2', '#e9dbce': '#f0eae2', '#a39689': '#b4a89c',
    '#6e6258': '#9e9185', '#ac9e8e': '#b4a89c', '#b8a899': '#bfb3a6',
    '#d97757': '#d97757', '#e08a6e': '#e2886a', '#f5b092': '#f0cab3',
    '#ffc19e': '#ffe0cc', '#85553e': '#8f5d44', '#5a4b40': '#5d4d41',
}


def macos_theme_stylesheet(stylesheet):
    """Recolor UI chrome only; image data, plot styles and paper stay intact."""
    return re.sub(r'#[0-9a-fA-F]{6}\b',
                  lambda match: MACOS_COLORS.get(match[0].lower(), match[0]), stylesheet)


class ScieFigApplication(QApplication):
    def __init__(self, arguments):
        super().__init__(arguments)
        self.project_window = None
        self.pending_projects = []

    def event(self, event):
        if event.type() == QEvent.Type.FileOpen:
            path = event.file()
            if Path(path).suffix.lower() == ".sfig":
                self.pending_projects.append(path)
                if self.project_window is not None:
                    QTimer.singleShot(0, self.open_pending_projects)
                return True
        return super().event(event)

    def open_pending_projects(self):
        if self.project_window is None:
            return
        from ui.controllers.project_open_controller import open_project_path
        while self.pending_projects:
            open_project_path(self.project_window, self.pending_projects.pop(0))
        self.project_window.showNormal()
        self.project_window.raise_()
        self.project_window.activateWindow()


class _MacScrollPresentation(QObject):
    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Polish:
            if isinstance(watched, QAbstractItemView) and not isinstance(watched, QHeaderView):
                # The Qt default moves tables by entire columns. A continuous
                # scrollbar must track pixels, including tables created lazily.
                watched.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
                if isinstance(watched, QTableView):
                    from ui.widgets.table_presentation import readable_table
                    readable_table(watched)
            if isinstance(watched, QAbstractScrollArea):
                watched.horizontalScrollBar().setTracking(True)
        return False


def configure_application(app):
    # Scientific images may exceed Qt/Pillow's general-purpose pixel budgets.
    # Reading keeps native dimensions; individual views may create previews.
    import os
    from PIL import Image
    from PyQt6.QtGui import QImageReader
    os.environ['QT_IMAGEIO_MAXALLOC'] = '0'
    QImageReader.setAllocationLimit(0)
    Image.MAX_IMAGE_PIXELS = None
    if sys.platform not in {'darwin', 'win32'}:
        return
    if not hasattr(app, '_mac_scroll_presentation'):
        app._mac_scroll_presentation = _MacScrollPresentation(app)
        app.installEventFilter(app._mac_scroll_presentation)
    app.setStyle("Fusion")
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    font.setPixelSize(13)
    app.setFont(font)
    palette = QPalette()
    for role, color in (
        (QPalette.ColorRole.Window, "#181512"),
        (QPalette.ColorRole.WindowText, "#f0eae2"),
        (QPalette.ColorRole.Base, "#1f1b17"),
        (QPalette.ColorRole.AlternateBase, "#26211c"),
        (QPalette.ColorRole.Text, "#f0eae2"),
        (QPalette.ColorRole.Button, "#2a241f"),
        (QPalette.ColorRole.ButtonText, "#f0eae2"),
        (QPalette.ColorRole.Highlight, "#d97757"),
        (QPalette.ColorRole.HighlightedText, "#1f130d"),
        (QPalette.ColorRole.ToolTipBase, "#2b241f"),
        (QPalette.ColorRole.ToolTipText, "#f3ede6"),
    ):
        palette.setColor(role, QColor(color))
    app.setPalette(palette)


def configure_window(window):
    if sys.platform not in {'darwin', 'win32'}:
        return
    if sys.platform == 'darwin':
        window.menuBar().setNativeMenuBar(True)
    from PyQt6.QtWidgets import QLayout
    window.layout().setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
    window.setMinimumSize(900, 640)
    screen = window.screen()
    if screen:
        area = screen.availableGeometry()
        window.resize(min(1440, int(area.width() * .94)), min(900, int(area.height() * .92)))
        window.move(area.center() - window.rect().center())
    from ui.widgets.app_shell import V9AppShell
    shell = window.findChild(V9AppShell)
    if shell:
        shell.set_rail_width(68)

