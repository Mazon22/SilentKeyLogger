"""Custom exe installer for Key Tracker."""

from __future__ import annotations

import os
import sys
import traceback
import zipfile
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QObject
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)


APP_NAME = "Key Tracker"
APP_EXE_NAME = "KeyTracker.exe"
DEFAULT_INSTALL_ROOT = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs"


def resource_path(name: str) -> Path:
    """Resolve a bundled runtime resource inside a PyInstaller build."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / name


def ensure_install_subfolder(path: str | Path) -> Path:
    """Append the application subfolder if the selected path doesn't include it yet."""
    selected = Path(path).expanduser()
    if selected.name.casefold() == APP_NAME.casefold():
        return selected
    return selected / APP_NAME


class InstallWorker(QObject):
    """Background worker that unpacks the embedded payload into the target folder."""

    progress_changed = Signal(int)
    status_changed = Signal(str)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, payload_zip: Path, install_dir: Path):
        super().__init__()
        self.payload_zip = payload_zip
        self.install_dir = install_dir

    def run(self) -> None:
        try:
            self.install_dir.mkdir(parents=True, exist_ok=True)

            with zipfile.ZipFile(self.payload_zip, "r") as archive:
                members = archive.infolist()
                total = max(len(members), 1)

                for index, member in enumerate(members, start=1):
                    archive.extract(member, self.install_dir)
                    percent = int(index * 100 / total)
                    self.progress_changed.emit(percent)
                    self.status_changed.emit(f"Installing {member.filename}")

            self.progress_changed.emit(100)
            self.status_changed.emit("Installation complete")
            self.finished.emit(str(self.install_dir))
        except Exception as exc:
            details = "".join(traceback.format_exception_only(type(exc), exc)).strip()
            self.failed.emit(details)


class InstallerTitleBar(QFrame):
    """Custom title bar styled like the main application."""

    def __init__(self, window: "InstallerWindow"):
        super().__init__(window)
        self._window = window
        self.setObjectName("TitleBar")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 8, 8)
        layout.setSpacing(10)

        self.lbl_title = QLabel(f"{APP_NAME} Installer", objectName="WindowTitle")
        self.lbl_meta = QLabel("Custom setup", objectName="WindowMeta")
        layout.addWidget(self.lbl_title, 0, Qt.AlignVCenter)
        layout.addWidget(self.lbl_meta, 0, Qt.AlignVCenter)
        layout.addStretch(1)

        self.btn_min = QPushButton("_")
        self.btn_close = QPushButton("X")

        for button in (self.btn_min, self.btn_close):
            button.setObjectName("WindowButton")
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedSize(34, 28)
            layout.addWidget(button)

        self.btn_min.setProperty("role", "min")
        self.btn_close.setProperty("role", "close")

        self.btn_min.clicked.connect(self._window.showMinimized)
        self.btn_close.clicked.connect(self._window.close)

    def _can_drag(self, pos) -> bool:
        child = self.childAt(pos)
        while child is not None and child is not self:
            if isinstance(child, QPushButton):
                return False
            child = child.parentWidget()
        return True

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._can_drag(event.position().toPoint()):
            handle = self.window().windowHandle()
            if handle is not None:
                handle.startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)


class InstallerWindow(QMainWindow):
    """Custom installer UI using the same visual language as the app."""

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self.payload_zip = resource_path("payload.zip")
        self.install_root = DEFAULT_INSTALL_ROOT
        self.final_install_dir = ensure_install_subfolder(self.install_root)
        self.worker_thread: QThread | None = None
        self.worker: InstallWorker | None = None
        self.installed_dir: Path | None = None

        self._setup_ui()
        self._apply_styles()
        self._sync_path_labels()

    def _setup_ui(self) -> None:
        self.setWindowTitle(f"{APP_NAME} Installer")
        self.resize(760, 560)
        self.setMinimumSize(720, 540)

        central = QWidget(objectName="Root")
        self.setCentralWidget(central)

        root_frame = QVBoxLayout(central)
        root_frame.setContentsMargins(6, 6, 6, 6)
        root_frame.setSpacing(0)

        self.window_surface = QFrame(objectName="WindowSurface")
        root_frame.addWidget(self.window_surface)

        root = QVBoxLayout(self.window_surface)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        self.title_bar = InstallerTitleBar(self)
        root.addWidget(self.title_bar)

        hero = QFrame(objectName="HeroCard")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(20, 18, 20, 18)
        hero_layout.setSpacing(6)

        hero_layout.addWidget(QLabel("Custom Installer", objectName="HeroEyebrow"))
        hero_layout.addWidget(QLabel(APP_NAME, objectName="HeroTitle"))

        subtitle = QLabel(
            "Install the application anywhere you want. "
            "A dedicated Key Tracker subfolder will always be created automatically.",
            objectName="HeroSubtitle",
        )
        subtitle.setWordWrap(True)
        hero_layout.addWidget(subtitle)
        root.addWidget(hero)

        path_card = QFrame(objectName="SectionCard")
        path_layout = QVBoxLayout(path_card)
        path_layout.setContentsMargins(18, 18, 18, 18)
        path_layout.setSpacing(10)

        path_layout.addWidget(QLabel("Install Location", objectName="SectionTitle"))

        base_label = QLabel("Selected base directory", objectName="FieldLabel")
        path_layout.addWidget(base_label)

        base_row = QHBoxLayout()
        base_row.setSpacing(10)

        self.base_path_edit = QLineEdit()
        self.base_path_edit.setReadOnly(True)
        self.base_path_edit.setObjectName("PathEdit")
        base_row.addWidget(self.base_path_edit, 1)

        self.btn_browse = QPushButton("Choose Folder")
        self.btn_browse.setProperty("variant", "secondary")
        self.btn_browse.clicked.connect(self._choose_install_root)
        base_row.addWidget(self.btn_browse)
        path_layout.addLayout(base_row)

        path_layout.addWidget(QLabel("Final install directory", objectName="FieldLabel"))

        self.final_path_label = QLabel(objectName="FinalPath")
        self.final_path_label.setWordWrap(True)
        path_layout.addWidget(self.final_path_label)

        hint = QLabel(
            "Whatever folder the user selects, the installer appends a dedicated "
            f"'{APP_NAME}' subfolder unless it is already present.",
            objectName="HintLabel",
        )
        hint.setWordWrap(True)
        path_layout.addWidget(hint)

        root.addWidget(path_card)

        actions_card = QFrame(objectName="SectionCard")
        actions_layout = QVBoxLayout(actions_card)
        actions_layout.setContentsMargins(18, 18, 18, 18)
        actions_layout.setSpacing(12)

        actions_layout.addWidget(QLabel("Install", objectName="SectionTitle"))

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        actions_layout.addWidget(self.progress)

        self.status_label = QLabel("Ready to install", objectName="StatusLabel")
        actions_layout.addWidget(self.status_label)

        self.launch_checkbox = QCheckBox("Launch Key Tracker after install")
        self.launch_checkbox.setChecked(True)
        actions_layout.addWidget(self.launch_checkbox)

        buttons_wrap = QHBoxLayout()
        buttons_wrap.setSpacing(0)
        buttons_wrap.addStretch(1)

        buttons = QHBoxLayout()
        buttons.setSpacing(12)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setProperty("variant", "secondary")
        self.btn_cancel.clicked.connect(self.close)
        buttons.addWidget(self.btn_cancel)

        self.btn_install = QPushButton("Install")
        self.btn_install.setProperty("variant", "primary")
        self.btn_install.clicked.connect(self._start_install)
        buttons.addWidget(self.btn_install)

        buttons_wrap.addLayout(buttons)
        buttons_wrap.addStretch(1)
        actions_layout.addLayout(buttons_wrap)

        root.addWidget(actions_card, 1)

        footer = QFrame(objectName="FooterBar")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(12, 8, 12, 8)
        footer_layout.setSpacing(10)

        self.footer_message = QLabel(
            "Installer payload is bundled into this exe. No external setup engine required.",
            objectName="FooterMessage",
        )
        footer_layout.addWidget(self.footer_message, 1)

        self.footer_target = QLabel("Installer", objectName="StatusMeta")
        footer_layout.addWidget(self.footer_target, 0, Qt.AlignRight)

        root.addWidget(footer)

    def _apply_styles(self) -> None:
        self.setStyleSheet(
            """
            QWidget {
                background: transparent;
                color: #F2F2F2;
                font-family: "Segoe UI";
                font-size: 10pt;
            }
            QWidget#Root {
                background: transparent;
            }
            QFrame#WindowSurface {
                background-color: #000000;
                border: 1px solid #1A1A1A;
                border-radius: 14px;
            }
            QFrame#TitleBar,
            QFrame#HeroCard,
            QFrame#SectionCard,
            QFrame#FooterBar {
                background-color: #050505;
                border: 1px solid #141414;
                border-radius: 12px;
            }
            QLabel {
                background: transparent;
                border: none;
            }
            QLabel#WindowTitle {
                color: #FFFFFF;
                font-size: 11pt;
                font-weight: 700;
            }
            QLabel#WindowMeta {
                color: #7D7D7D;
                font-size: 9pt;
            }
            QPushButton#WindowButton {
                background-color: transparent;
                color: #A9A9A9;
                border: 1px solid #1A1A1A;
                border-radius: 8px;
                padding: 0px;
                font-size: 8.5pt;
                font-weight: 700;
                min-width: 34px;
                max-width: 34px;
                min-height: 28px;
                max-height: 28px;
            }
            QPushButton#WindowButton:hover {
                background-color: #111111;
                color: #FFFFFF;
                border-color: #2A2A2A;
            }
            QPushButton#WindowButton[role="close"]:hover {
                background-color: #FFFFFF;
                color: #000000;
                border-color: #FFFFFF;
            }
            QLabel#HeroEyebrow {
                color: #7D7D7D;
                font-size: 9pt;
                font-weight: 700;
            }
            QLabel#HeroTitle {
                color: #FFFFFF;
                font-size: 26pt;
                font-weight: 700;
            }
            QLabel#HeroSubtitle,
            QLabel#HintLabel {
                color: #A2AFC2;
                font-size: 10pt;
            }
            QLabel#SectionTitle {
                color: #FFFFFF;
                font-size: 15pt;
                font-weight: 700;
            }
            QLabel#FieldLabel {
                color: #D5D5D5;
                font-size: 9pt;
                font-weight: 600;
            }
            QLabel#FinalPath {
                color: #FFFFFF;
                font-family: "Cascadia Code";
                font-size: 10pt;
                font-weight: 700;
                background-color: #000000;
                border: 1px solid #1F1F1F;
                border-radius: 12px;
                padding: 12px;
            }
            QLabel#StatusLabel {
                color: #D6D6D6;
                font-size: 10pt;
            }
            QLabel#FooterMessage {
                color: #D6D6D6;
                font-size: 9.5pt;
            }
            QLabel#StatusMeta {
                color: #7D7D7D;
                font-size: 9pt;
                padding-left: 10px;
            }
            QLineEdit#PathEdit {
                background-color: #000000;
                color: #FFFFFF;
                border: 1px solid #1F1F1F;
                border-radius: 12px;
                padding: 10px 12px;
            }
            QProgressBar {
                background-color: #050505;
                color: #FFFFFF;
                border: 1px solid #1F1F1F;
                border-radius: 12px;
                padding: 4px;
                text-align: center;
                font-weight: 700;
            }
            QProgressBar::chunk {
                background-color: #FFFFFF;
                border-radius: 8px;
            }
            QPushButton {
                min-width: 170px;
                max-width: 190px;
                min-height: 44px;
                padding: 10px 18px;
                border-radius: 14px;
                border: 1px solid #1F1F1F;
                background-color: #0A0A0A;
                color: #FFFFFF;
                font-size: 10.5pt;
                font-weight: 700;
            }
            QPushButton:hover {
                background-color: #141414;
                border-color: #343434;
            }
            QPushButton:pressed {
                background-color: #1B1B1B;
            }
            QPushButton:disabled {
                background-color: #090909;
                color: #5F5F5F;
                border-color: #141414;
            }
            QPushButton[variant="primary"] {
                background-color: #FFFFFF;
                color: #000000;
                border-color: #FFFFFF;
            }
            QPushButton[variant="primary"]:hover {
                background-color: #F2F2F2;
            }
            QPushButton[variant="primary"]:pressed {
                background-color: #DDDDDD;
            }
            QPushButton[variant="secondary"] {
                background-color: #0A0A0A;
                color: #FFFFFF;
                border-color: #1F1F1F;
            }
            QPushButton[variant="secondary"]:hover {
                background-color: #141414;
                border-color: #343434;
            }
            QPushButton[variant="secondary"]:pressed {
                background-color: #1B1B1B;
            }
            QCheckBox {
                color: #D6D6D6;
                spacing: 8px;
            }
            QCheckBox::indicator {
                width: 18px;
                height: 18px;
                border-radius: 6px;
                border: 1px solid #2A2A2A;
                background-color: #050505;
            }
            QCheckBox::indicator:checked {
                background-color: #FFFFFF;
                border-color: #FFFFFF;
            }
            """
        )

    def _sync_path_labels(self) -> None:
        self.base_path_edit.setText(str(self.install_root))
        self.final_path_label.setText(str(self.final_install_dir))
        self.footer_target.setText(self.final_install_dir.name)

    def _choose_install_root(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            "Choose installation folder",
            str(self.install_root),
        )
        if not selected:
            return

        self.install_root = Path(selected)
        self.final_install_dir = ensure_install_subfolder(self.install_root)
        self._sync_path_labels()

    def _set_installing(self, installing: bool) -> None:
        self.btn_browse.setEnabled(not installing)
        self.btn_cancel.setEnabled(not installing)
        self.btn_install.setEnabled(not installing)
        self.launch_checkbox.setEnabled(not installing)

    def _set_footer_message(self, message: str) -> None:
        self.footer_message.setText(message)

    def _start_install(self) -> None:
        if not self.payload_zip.exists():
            QMessageBox.critical(self, "Payload Missing", f"Bundled payload not found: {self.payload_zip}")
            return

        self.final_install_dir = ensure_install_subfolder(self.install_root)
        self._sync_path_labels()
        self.progress.setValue(0)
        self.status_label.setText("Preparing installation...")
        self._set_footer_message("Preparing installation...")
        self._set_installing(True)

        self.worker_thread = QThread(self)
        self.worker = InstallWorker(self.payload_zip, self.final_install_dir)
        self.worker.moveToThread(self.worker_thread)

        self.worker_thread.started.connect(self.worker.run)
        self.worker.progress_changed.connect(self.progress.setValue)
        self.worker.status_changed.connect(self.status_label.setText)
        self.worker.status_changed.connect(self._set_footer_message)
        self.worker.finished.connect(self._on_install_finished)
        self.worker.failed.connect(self._on_install_failed)
        self.worker.finished.connect(self.worker_thread.quit)
        self.worker.failed.connect(self.worker_thread.quit)
        self.worker_thread.finished.connect(self.worker_thread.deleteLater)

        self.worker_thread.start()

    def _on_install_finished(self, install_dir: str) -> None:
        self.installed_dir = Path(install_dir)
        self._set_installing(False)
        self.status_label.setText(f"Installed to {install_dir}")
        self._set_footer_message("Installation complete")
        QMessageBox.information(self, "Install Complete", f"{APP_NAME} was installed to:\n{install_dir}")

        if self.launch_checkbox.isChecked():
            self._launch_installed_app()

    def _on_install_failed(self, message: str) -> None:
        self._set_installing(False)
        self.status_label.setText("Installation failed")
        self._set_footer_message("Installation failed")
        QMessageBox.critical(self, "Install Failed", message)

    def _launch_installed_app(self) -> None:
        if not self.installed_dir:
            return

        target = self.installed_dir / APP_EXE_NAME
        if not target.exists():
            return

        os.startfile(str(target))


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName(f"{APP_NAME} Installer")
    app.setFont(QFont("Segoe UI", 10))

    window = InstallerWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
