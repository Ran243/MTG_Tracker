"""Starting the window: the application's style and fonts, an error hook, and
main(), which puts the parts together."""

import os
import sys
import traceback

from PySide6.QtWidgets import QApplication

from . import bundle
from .settings import Settings, Workspace
from .theme import Style, theme
from .window import MainWindow


def setup_app(app):
    app.setApplicationName(MainWindow.TITLE)
    app.style_ref = Style("Fusion")  # kept referenced for as long as the app uses it
    app.setStyle(app.style_ref)
    theme.pick_fonts()
    app.setFont(theme.font(10))


def install_error_hook(window):
    """Show errors in the Log page instead of losing them (pythonw has no console)."""
    def report(kind, value, tb):
        text = "".join(traceback.format_exception(kind, value, tb))
        if sys.__stderr__:
            sys.__stderr__.write(text)
        try:
            window.log.add("\n" + text)
            window.toast.show_message("Something went wrong. The Log page has the details.")
        except Exception:
            pass
    sys.excepthook = report


def main(argv=None):
    if sys.platform == "win32" and not bundle.frozen():  # the app's .exe has an icon of its own
        try:  # so the taskbar shows this window's icon rather than Python's
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MTGO.MatchHistory")
        except (AttributeError, OSError):
            pass
    app = QApplication(sys.argv if argv is None else argv)
    setup_app(app)
    workspace = Workspace()
    try:
        os.makedirs(workspace.folder, exist_ok=True)  # the app's own folder, the first time
    except OSError:
        pass  # then the settings aren't kept, as when the file can't be written
    window = MainWindow(workspace, Settings.load(workspace))
    install_error_hook(window)
    window.show()
    return app.exec()
