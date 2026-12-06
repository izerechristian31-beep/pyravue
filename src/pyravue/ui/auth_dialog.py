"""Premium local welcome, sign-in and first-launch setup wizard."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.auth import auth_service
from ..core.config import config_service
from . import theme
from .widgets import IconTile, ToggleSwitch, badge, label


class BrandPanel(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(430)
        self.setStyleSheet(
            "BrandPanel { background: qlineargradient(x1:0, y1:0, x2:1, y2:1,"
            " stop:0 #0A1428, stop:0.55 #0D1A33, stop:1 #16102E);"
            " border: 1px solid #1C2946; border-radius: 18px; }"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(34, 34, 34, 30)
        layout.setSpacing(18)

        logo_row = QHBoxLayout()
        logo_row.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(theme.logo_pixmap(48))
        logo.setFixedSize(48, 48)
        logo_row.addWidget(logo)
        text = QVBoxLayout()
        text.setSpacing(0)
        title = label("PYRAVUE", "h1")
        title.setStyleSheet("font-size: 26px; font-weight: 800; letter-spacing: 4px;")
        text.addWidget(title)
        text.addWidget(label("INTELLIGENT OFFLINE VIDEO", "dim"))
        logo_row.addLayout(text)
        logo_row.addStretch(1)
        layout.addLayout(logo_row)

        layout.addWidget(label(theme.TAGLINE, "h2"))
        layout.addWidget(
            label(
                "A private video ecosystem that runs on your own computers and your own "
                "local network. No cloud account, no advertising, no telemetry.",
                "muted",
                wrap=True,
            )
        )
        layout.addSpacing(4)

        features = [
            ("shield", "Explicit PIN pairing", "A device is trusted only after a local human approves it."),
            ("transfer", "Verified transfers", "Range resume plus SHA-256 checks before any file is published."),
            ("network", "LAN-only mesh", "The peer service binds a local interface, never the public internet."),
            ("brain", "Local rule engine", "Recommendations are computed from your own library, not a cloud model."),
        ]
        for icon_name, title_text, body in features:
            row = QHBoxLayout()
            row.setSpacing(11)
            row.addWidget(IconTile(icon_name, color=theme.P.primary, size=36))
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(label(title_text, "h3"))
            text.addWidget(label(body, "muted", wrap=True))
            row.addLayout(text, 1)
            layout.addLayout(row)

        layout.addStretch(1)
        chips = QHBoxLayout()
        chips.setSpacing(6)
        for text_value, tone in (
            ("Offline-first", "blue"),
            ("Open source friendly", "violet"),
            ("No telemetry", "gray"),
        ):
            chips.addWidget(badge(text_value, tone))
        chips.addStretch(1)
        layout.addLayout(chips)
        layout.addWidget(label(f"{theme.STAGE} · v{theme.VERSION}", "dim"))


def _frame_page() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setStyleSheet(
        "QFrame { background: #0B1220; border: 1px solid #1C2946; border-radius: 18px; }"
    )
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(38, 32, 38, 30)
    layout.setSpacing(14)
    return frame, layout


class AuthDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("PYRAVUE - Welcome")
        self.setMinimumSize(980, 620)
        self.resize(1040, 660)
        self.username = ""
        self._first_run = not auth_service.has_users()
        self._mode = "signup" if self._first_run else "login"
        self._needs_setup = bool(
            self._first_run and not config_service.get_json("setup_complete", False)
        )
        self._build()
        self._apply_mode()
        if self._first_run:
            self.stack.setCurrentWidget(self.welcome_page)
        else:
            self.stack.setCurrentWidget(self.form_page)

    # ------------------------------------------------------------------
    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(18)
        root.addWidget(BrandPanel())

        self.stack = QStackedWidget()
        self.welcome_page = self._build_welcome()
        self.form_page, form_layout = _frame_page()
        self._build_form(form_layout)
        self.setup_page = self._build_setup()
        self.stack.addWidget(self.welcome_page)
        self.stack.addWidget(self.form_page)
        self.stack.addWidget(self.setup_page)
        root.addWidget(self.stack, 1)

    # ------------------------------------------------------------------
    def _build_welcome(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(14)

        top = QHBoxLayout()
        top.addWidget(label("FIRST LAUNCH", "dim"))
        top.addStretch(1)
        top.addWidget(badge("LOCAL ONLY", "violet"))
        layout.addLayout(top)

        layout.addWidget(label("Welcome to your private video network", "display"))
        layout.addWidget(
            label(
                "PYRAVUE turns your own computers into a small, private video mesh. "
                "Create a local account to protect this installation, then set up the "
                "device name and network preferences.",
                "body",
                wrap=True,
            )
        )
        layout.addSpacing(2)
        for icon_name, title_text, body in (
            ("user", "Local account", "Your password is hashed and stored only on this computer."),
            ("wifi", "Nearby devices", "Pair with a PIN before anything is shared or downloaded."),
            ("shield", "Honest by design", "No telemetry, no cloud AI, no DRM circumvention."),
        ):
            row = QHBoxLayout()
            row.setSpacing(11)
            row.addWidget(IconTile(icon_name, color=theme.primary(), size=34))
            text = QVBoxLayout()
            text.setSpacing(1)
            text.addWidget(label(title_text, "h3"))
            text.addWidget(label(body, "muted", wrap=True))
            row.addLayout(text, 1)
            layout.addLayout(row)
        layout.addStretch(1)

        start = QPushButton("Create local account")
        start.setProperty("variant", "primary")
        start.setMinimumHeight(44)
        start.setCursor(Qt.CursorShape.PointingHandCursor)
        start.clicked.connect(self._start_signup)
        layout.addWidget(start)

        signin = QPushButton("I already have an account")
        signin.setProperty("variant", "outline")
        signin.setMinimumHeight(40)
        signin.setCursor(Qt.CursorShape.PointingHandCursor)
        signin.clicked.connect(self._start_login)
        layout.addWidget(signin)

        layout.addWidget(
            label(
                "There is no remote account service, so passwords cannot be recovered. "
                "Everything stays on this computer.",
                "dim",
                wrap=True,
            )
        )
        return page

    def _start_signup(self) -> None:
        self._mode = "signup"
        self._apply_mode()
        self.stack.setCurrentWidget(self.form_page)

    def _start_login(self) -> None:
        self._mode = "login"
        self._apply_mode()
        self.stack.setCurrentWidget(self.form_page)

    # ------------------------------------------------------------------
    def _build_form(self, form_layout: QVBoxLayout) -> None:
        top = QHBoxLayout()
        top.addWidget(label("Welcome to your private video network", "dim"))
        top.addStretch(1)
        self.mode_badge = badge("FIRST LAUNCH", "violet" if self._first_run else "blue")
        top.addWidget(self.mode_badge)
        form_layout.addLayout(top)

        self.heading = label("Create your local account", "display")
        form_layout.addWidget(self.heading)
        self.subheading = label(
            "This account protects the desktop application on this computer. It is not sent anywhere.",
            "muted",
            wrap=True,
        )
        form_layout.addWidget(self.subheading)

        tabs = QHBoxLayout()
        tabs.setSpacing(6)
        self.tab_group = QButtonGroup(self)
        self.tab_group.setExclusive(True)
        self.login_tab = QPushButton("Sign in")
        self.signup_tab = QPushButton("Create account")
        for index, button in enumerate((self.login_tab, self.signup_tab)):
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(
                "QPushButton { background: transparent; border: 1px solid transparent;"
                " border-radius: 9px; padding: 8px 16px; color: #8D9BB5; font-weight: 600; }"
                "QPushButton:hover { color: #E9EFFB; }"
                "QPushButton:checked { background: #16213A; border-color: #2A3B5E; color: #FFFFFF; }"
            )
            self.tab_group.addButton(button, index)
            tabs.addWidget(button)
        tabs.addStretch(1)
        self.tab_group.idClicked.connect(self._on_tab)
        form_layout.addLayout(tabs)

        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Username")
        self.username_input.setMinimumHeight(44)
        form_layout.addWidget(label("USERNAME", "dim"))
        form_layout.addWidget(self.username_input)

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Password")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_input.setMinimumHeight(44)
        form_layout.addWidget(label("PASSWORD", "dim"))
        form_layout.addWidget(self.password_input)

        self.confirm_input = QLineEdit()
        self.confirm_input.setPlaceholderText("Confirm password")
        self.confirm_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.confirm_input.setMinimumHeight(44)
        self.confirm_label = label("CONFIRM PASSWORD", "dim")
        form_layout.addWidget(self.confirm_label)
        form_layout.addWidget(self.confirm_input)

        self.error_label = label("", "muted", wrap=True)
        self.error_label.setStyleSheet("color: #FCA5A5; font-size: 12px;")
        self.error_label.setVisible(False)
        form_layout.addWidget(self.error_label)

        self.success_label = label("", "muted", wrap=True)
        self.success_label.setStyleSheet("color: #7DE7C0; font-size: 12px;")
        self.success_label.setVisible(False)
        form_layout.addWidget(self.success_label)

        self.submit = QPushButton("Create account")
        self.submit.setProperty("variant", "primary")
        self.submit.setMinimumHeight(44)
        self.submit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.submit.clicked.connect(self._submit)
        form_layout.addWidget(self.submit)

        self.password_input.returnPressed.connect(self._submit)
        self.confirm_input.returnPressed.connect(self._submit)
        self.username_input.returnPressed.connect(lambda: self.password_input.setFocus())

        form_layout.addSpacing(4)
        form_layout.addWidget(
            label(
                "Passwords are hashed with PBKDF2-HMAC-SHA256 (100,000 iterations) and "
                "never stored in plain text. There is no password recovery because there "
                "is no remote account service.",
                "dim",
                wrap=True,
            )
        )
        form_layout.addStretch(1)

        footer = QHBoxLayout()
        footer.addWidget(label("Network setup can be completed after signing in.", "dim"))
        footer.addStretch(1)
        cancel = QPushButton("Quit")
        cancel.setProperty("variant", "ghost")
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        form_layout.addLayout(footer)

    # ------------------------------------------------------------------
    def _build_setup(self) -> QWidget:
        page, layout = _frame_page()

        top = QHBoxLayout()
        top.addWidget(label("SETUP WIZARD", "dim"))
        top.addStretch(1)
        top.addWidget(badge("STEP 2 OF 2", "blue"))
        layout.addLayout(top)

        layout.addWidget(label("Set up this computer", "display"))
        layout.addWidget(
            label(
                "Choose how this installation appears and whether it joins the local "
                "network. Every option can be changed later in Settings.",
                "muted",
                wrap=True,
            )
        )

        layout.addWidget(label("DEVICE NAME", "dim"))
        self.device_name_input = QLineEdit(config_service.device_name())
        self.device_name_input.setMinimumHeight(44)
        self.device_name_input.setPlaceholderText("e.g. Studio PC")
        layout.addWidget(self.device_name_input)

        self.discovery_toggle = ToggleSwitch()
        self.discovery_toggle.setChecked(config_service.discovery_enabled())
        layout.addWidget(
            self._toggle_row(
                "Discover nearby devices",
                "Advertise over mDNS so paired computers can find this device on your LAN.",
                self.discovery_toggle,
            )
        )

        self.setup_offline_toggle = ToggleSwitch()
        self.setup_offline_toggle.setChecked(
            bool(config_service.get_json("pref_offline_mode", False))
        )
        layout.addWidget(
            self._toggle_row(
                "Start in offline-first mode",
                "Blocks remote libraries and downloads until you turn it off. Local "
                "playback and the library keep working.",
                self.setup_offline_toggle,
            )
        )

        layout.addStretch(1)
        finish = QPushButton("Finish setup")
        finish.setProperty("variant", "primary")
        finish.setMinimumHeight(44)
        finish.setCursor(Qt.CursorShape.PointingHandCursor)
        finish.clicked.connect(self._finish_setup)
        layout.addWidget(finish)
        layout.addWidget(
            label(
                "The peer server binds a local LAN interface only and is never exposed "
                "to the public internet.",
                "dim",
                wrap=True,
            )
        )
        return page

    def _toggle_row(self, title: str, body: str, switch: ToggleSwitch) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(12)
        text = QVBoxLayout()
        text.setSpacing(1)
        text.addWidget(label(title, "body"))
        text.addWidget(label(body, "dim", wrap=True))
        layout.addLayout(text, 1)
        layout.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    # ------------------------------------------------------------------
    def _on_tab(self, index: int) -> None:
        self._mode = "login" if index == 0 else "signup"
        self._apply_mode()

    def _apply_mode(self) -> None:
        login = self._mode == "login"
        self.login_tab.setChecked(login)
        self.signup_tab.setChecked(not login)
        self.heading.setText("Sign in to PYRAVUE" if login else "Create your local account")
        self.subheading.setText(
            "Enter the local account that protects this installation."
            if login
            else "Choose a username and password for this computer. Nothing leaves the device."
        )
        self.submit.setText("Sign in" if login else "Create account")
        self.confirm_label.setVisible(not login)
        self.confirm_input.setVisible(not login)
        self.error_label.setVisible(False)
        self.success_label.setVisible(False)
        if not login:
            self.mode_badge.setText("FIRST LAUNCH" if self._first_run else "NEW ACCOUNT")
            self.mode_badge.setProperty("tone", "violet")
        else:
            self.mode_badge.setText("LOCAL ACCOUNT")
            self.mode_badge.setProperty("tone", "blue")
        theme.repolish(self.mode_badge)
        self.username_input.setFocus()

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(True)
        self.success_label.setVisible(False)

    def _submit(self) -> None:
        username = self.username_input.text().strip()
        password = self.password_input.text()
        if not username:
            self._show_error("Enter a username.")
            return
        if len(username) < 3:
            self._show_error("Usernames must be at least 3 characters.")
            return
        if not password:
            self._show_error("Enter a password.")
            return
        if self._mode == "signup":
            if len(password) < 6:
                self._show_error("Use at least 6 characters for your password.")
                return
            if password != self.confirm_input.text():
                self._show_error("The two passwords do not match.")
                return
            if auth_service.signup(username, password):
                self._first_run = False
                self._mode = "login"
                self._apply_mode()
                self.username_input.setText(username)
                self.password_input.clear()
                self.confirm_input.clear()
                self.success_label.setText(
                    "Account created on this computer. Sign in to continue."
                )
                self.success_label.setVisible(True)
                self.password_input.setFocus()
            else:
                self._show_error("That username is already taken on this device.")
            return

        if auth_service.login(username, password):
            self.username = username
            if self._needs_setup:
                self._enter_setup()
            else:
                self.accept()
        else:
            self._show_error("Invalid username or password.")
            self.password_input.selectAll()
            self.password_input.setFocus()

    def _enter_setup(self) -> None:
        self.device_name_input.setText(config_service.device_name())
        self.stack.setCurrentWidget(self.setup_page)
        self.device_name_input.setFocus()
        self.device_name_input.selectAll()

    def _finish_setup(self) -> None:
        name = self.device_name_input.text().strip()
        if name:
            config_service.set_setting("device_name", name)
        config_service.set_setting(
            "discovery_enabled", "1" if self.discovery_toggle.isChecked() else "0"
        )
        config_service.set_json(
            "pref_offline_mode", bool(self.setup_offline_toggle.isChecked())
        )
        config_service.set_json("setup_complete", True)
        self.accept()
