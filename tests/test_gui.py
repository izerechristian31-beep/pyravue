import pytest
import sys
from PySide6.QtWidgets import QApplication
from pyravue.ui.main_window import MainWindow

@pytest.fixture
def app():
    # Only one QApplication can exist per process
    app = QApplication.instance()
    if not app:
        app = QApplication(sys.argv)
    yield app

def test_main_window(app):
    window = MainWindow()
    assert window.windowTitle() == "PYRAVUE - Intelligent Offline Video"
    assert window.sidebar.count() == 14
    assert window.content_stack.count() == 14
    window.go_to("library")
    assert window.content_stack.currentWidget() is window._pages["library"]
    window.close()
