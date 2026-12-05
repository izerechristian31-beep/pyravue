"""PYRAVUE application entry point (PySide6 + qasync)."""

from __future__ import annotations

import asyncio
import logging
import sys

from PySide6.QtWidgets import QApplication, QDialog
from qasync import QEventLoop

from .ui import theme
from .ui.auth_dialog import AuthDialog
from .ui.main_window import MainWindow


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app = QApplication(sys.argv)
    app.setApplicationName("PYRAVUE")
    app.setApplicationDisplayName("PYRAVUE")
    app.setOrganizationName("PYRAVUE")
    theme.apply_theme(app)
    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)

    dialog = AuthDialog()
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return

    window = MainWindow(username=dialog.username)
    window.show()

    try:
        with loop:
            loop.run_forever()
    except KeyboardInterrupt:
        pass
    finally:
        # ``QEventLoop.run_forever()`` is synchronous and returns when Qt quits.
        # Give the network engine a chance to close sockets and servers cleanly.
        if not loop.is_closed():
            try:
                loop.run_until_complete(asyncio.wait_for(window.shutdown_async(), 10))
            except Exception:
                logging.getLogger(__name__).exception("Shutdown failed")


if __name__ == "__main__":
    main()
