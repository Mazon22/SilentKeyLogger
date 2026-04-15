"""Minimal monochrome desktop UI for Key Tracker built with PySide6 Widgets."""

from pathlib import Path
import re
import sys

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from config import (
    APP_FONT_FAMILY,
    APP_FONT_SIZE,
    AUTO_SAVE_INTERVAL,
    COLORS,
    MAX_DISPLAY_ENTRIES,
    WINDOW_HEIGHT,
    WINDOW_MIN_HEIGHT,
    WINDOW_MIN_WIDTH,
    WINDOW_TITLE,
    WINDOW_WIDTH,
)
from keylogger import KeyTracker
from utils import clear_log_file, save_log


THEME_PATH = Path(__file__).with_name("theme.qss")
ENTRY_RE = re.compile(r"^\[(?P<timestamp>[^\]]+)\]\s*(?P<body>.*)$")
DISPLAY_PREFIX_RE = re.compile(r"^[^\w<]+", re.UNICODE)
EVENT_PREFIX_RE = re.compile(r"^(KEY|MOUSE)\s+", re.IGNORECASE)
MOUSE_COORD_RE = re.compile(r"\(-?\d+,\s*-?\d+\)$")
MOUSE_PREFIXES = ("LMB", "RMB", "MMB", "XBUTTON", "BUTTON.")
RESIZE_MARGIN = 6


def _extract_event_parts(entry: str) -> tuple[str, str]:
    match = ENTRY_RE.match(entry.strip())
    if not match:
        return "--:--:--", entry.strip() or "Unknown input"
    return match.group("timestamp"), match.group("body").strip() or "Unknown input"


def _clean_event_body(body: str) -> str:
    cleaned = DISPLAY_PREFIX_RE.sub("", body, count=1).strip()
    cleaned = EVENT_PREFIX_RE.sub("", cleaned, count=1).strip()
    return cleaned or body.strip() or "Unknown input"


def _event_kind(entry: str) -> str:
    _, body = _extract_event_parts(entry)
    clean_body = _clean_event_body(body)
    if body.upper().startswith("MOUSE "):
        return "mouse"
    if MOUSE_COORD_RE.search(clean_body):
        return "mouse"
    if clean_body.upper().startswith(MOUSE_PREFIXES):
        return "mouse"
    return "keyboard"


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


class ResizeRoot(QWidget):
    """Transparent outer frame used for custom edge-resize in frameless mode."""

    def __init__(self, window: "KeyTrackerWindow"):
        super().__init__()
        self._window = window
        self.setMouseTracking(True)

    def _edges_at(self, pos) -> Qt.Edges:
        if self._window.isMaximized():
            return Qt.Edges()

        rect = self.rect()
        edges = Qt.Edges()

        if pos.x() <= RESIZE_MARGIN:
            edges |= Qt.LeftEdge
        elif pos.x() >= rect.width() - RESIZE_MARGIN:
            edges |= Qt.RightEdge

        if pos.y() <= RESIZE_MARGIN:
            edges |= Qt.TopEdge
        elif pos.y() >= rect.height() - RESIZE_MARGIN:
            edges |= Qt.BottomEdge

        return edges

    def _cursor_for_edges(self, edges: Qt.Edges):
        if edges in (Qt.LeftEdge, Qt.RightEdge):
            return Qt.SizeHorCursor
        if edges in (Qt.TopEdge, Qt.BottomEdge):
            return Qt.SizeVerCursor
        if edges in (Qt.TopEdge | Qt.LeftEdge, Qt.BottomEdge | Qt.RightEdge):
            return Qt.SizeFDiagCursor
        if edges in (Qt.TopEdge | Qt.RightEdge, Qt.BottomEdge | Qt.LeftEdge):
            return Qt.SizeBDiagCursor
        return Qt.ArrowCursor

    def mouseMoveEvent(self, event) -> None:
        self.setCursor(self._cursor_for_edges(self._edges_at(event.position().toPoint())))
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            edges = self._edges_at(event.position().toPoint())
            handle = self._window.windowHandle()
            if edges and handle is not None:
                handle.startSystemResize(edges)
                event.accept()
                return
        super().mousePressEvent(event)

    def leaveEvent(self, event) -> None:
        self.unsetCursor()
        super().leaveEvent(event)


class TitleBar(QFrame):
    """Custom title bar with move/min/max/close controls."""

    def __init__(self, window: "KeyTrackerWindow"):
        super().__init__(window)
        self._window = window
        self.setObjectName("TitleBar")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 8, 8)
        layout.setSpacing(10)

        self.lbl_title = QLabel("Key Tracker", objectName="WindowTitle")
        self.lbl_meta = QLabel("XButton1 toggle", objectName="WindowMeta")
        self.lbl_status = QLabel("STOPPED", objectName="StatusPill")
        self.lbl_status.setAlignment(Qt.AlignCenter)

        layout.addWidget(self.lbl_title, 0, Qt.AlignVCenter)
        layout.addWidget(self.lbl_meta, 0, Qt.AlignVCenter)
        layout.addStretch(1)
        layout.addWidget(self.lbl_status, 0, Qt.AlignVCenter)

        self.btn_min = QPushButton("_")
        self.btn_max = QPushButton("[]")
        self.btn_close = QPushButton("X")

        for button in (self.btn_min, self.btn_max, self.btn_close):
            button.setObjectName("WindowButton")
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedSize(34, 28)
            layout.addWidget(button)

        self.btn_min.setProperty("role", "min")
        self.btn_max.setProperty("role", "max")
        self.btn_close.setProperty("role", "close")

        self.btn_min.clicked.connect(self._window.showMinimized)
        self.btn_max.clicked.connect(self._window.toggle_maximize_restore)
        self.btn_close.clicked.connect(self._window.close)

    def sync_window_state(self, maximized: bool) -> None:
        self.btn_max.setText("O" if maximized else "[]")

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

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._can_drag(event.position().toPoint()):
            self._window.toggle_maximize_restore()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class EventRowWidget(QFrame):
    """Single-row event card with minimal monochrome styling."""

    def __init__(self, entry: str):
        super().__init__()
        timestamp, body = _extract_event_parts(entry)
        kind = _event_kind(entry)

        self.setObjectName("EventRow")
        self.setProperty("kind", kind)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

        root = QHBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(12)

        accent = QFrame()
        accent.setObjectName("EventAccent")
        accent.setProperty("kind", kind)
        accent.setFixedWidth(3)
        root.addWidget(accent)

        time_label = QLabel(timestamp)
        time_label.setObjectName("EventTime")
        time_label.setAlignment(Qt.AlignCenter)
        time_label.setMinimumWidth(82)
        root.addWidget(time_label, 0, Qt.AlignVCenter)

        title = QLabel(_clean_event_body(body))
        title.setObjectName("EventTitle")
        title.setWordWrap(True)
        root.addWidget(title, 1)

        tag = QLabel("MOUSE" if kind == "mouse" else "KEY")
        tag.setObjectName("EventTag")
        tag.setProperty("kind", kind)
        tag.setAlignment(Qt.AlignCenter)
        root.addWidget(tag, 0, Qt.AlignVCenter)


class KeyTrackerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._is_exiting = False

        self.key_tracker = KeyTracker()
        self.log_entries: list[str] = []
        self.auto_save_timer = QTimer(self)
        self.keyboard_count = 0
        self.mouse_count = 0

        self.key_tracker.start()

        self._setup_ui()
        self._setup_tray()
        self._connect_signals()
        self._apply_styles()
        self._sync_window_frame()
        self._sync_tracking_ui(self.key_tracker.is_tracking())
        self._sync_log_ui()
        self._start_auto_save()

    def _setup_ui(self) -> None:
        self.setWindowTitle(WINDOW_TITLE)
        self.resize(WINDOW_WIDTH, WINDOW_HEIGHT)
        self.setMinimumSize(WINDOW_MIN_WIDTH, WINDOW_MIN_HEIGHT)

        central = ResizeRoot(self)
        central.setObjectName("Root")
        self.setCentralWidget(central)

        self.root_layout = QVBoxLayout(central)
        self.root_layout.setContentsMargins(RESIZE_MARGIN, RESIZE_MARGIN, RESIZE_MARGIN, RESIZE_MARGIN)
        self.root_layout.setSpacing(0)

        self.window_surface = QFrame(objectName="WindowSurface")
        self.root_layout.addWidget(self.window_surface)

        root = QVBoxLayout(self.window_surface)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        self.title_bar = TitleBar(self)
        root.addWidget(self.title_bar)

        controls_wrap = QHBoxLayout()
        controls_wrap.setSpacing(0)
        controls_wrap.addStretch(1)

        controls = QHBoxLayout()
        controls.setSpacing(12)

        self.btn_start = QPushButton("Start")
        self.btn_start.setProperty("variant", "primary")
        self.btn_stop = QPushButton("Stop")
        self.btn_stop.setProperty("variant", "secondary")
        self.btn_stop.setEnabled(False)
        self.btn_clear = QPushButton("Clear")
        self.btn_clear.setProperty("variant", "secondary")
        self.btn_save = QPushButton("Save Log")
        self.btn_save.setProperty("variant", "secondary")

        for button in (self.btn_start, self.btn_stop, self.btn_clear, self.btn_save):
            button.setFixedHeight(44)
            button.setMinimumWidth(170)
            button.setMaximumWidth(190)
            controls.addWidget(button)

        controls_wrap.addLayout(controls)
        controls_wrap.addStretch(1)
        root.addLayout(controls_wrap)

        log_card = QFrame(objectName="LogCard")
        log_layout = QVBoxLayout(log_card)
        log_layout.setContentsMargins(12, 12, 12, 12)
        log_layout.setSpacing(10)

        log_header = QHBoxLayout()
        log_header.setSpacing(10)

        title_stack = QVBoxLayout()
        title_stack.setSpacing(2)
        title_stack.addWidget(QLabel("Keys", objectName="StreamTitle"))
        title_stack.addWidget(QLabel("Keyboard and mouse events", objectName="StreamCaption"))
        log_header.addLayout(title_stack, 1)

        chips = QHBoxLayout()
        chips.setSpacing(8)

        self.lbl_keyboard_total = QLabel("Keyboard 0", objectName="MetaChip")
        self.lbl_keyboard_total.setProperty("kind", "keyboard")
        self.lbl_mouse_total = QLabel("Mouse 0", objectName="MetaChip")
        self.lbl_mouse_total.setProperty("kind", "mouse")
        self.lbl_event_total = QLabel("0", objectName="MetaChip")
        self.lbl_event_total.setProperty("kind", "total")

        for chip in (self.lbl_keyboard_total, self.lbl_mouse_total, self.lbl_event_total):
            chip.setAlignment(Qt.AlignCenter)
            chips.addWidget(chip)

        log_header.addLayout(chips)
        log_layout.addLayout(log_header)

        self.log_stack = QStackedWidget(objectName="LogStack")

        self.empty_state = self._create_empty_state()
        self.log_list = QListWidget(objectName="LogList")
        self.log_list.setFrameShape(QFrame.NoFrame)
        self.log_list.setSelectionMode(QAbstractItemView.NoSelection)
        self.log_list.setFocusPolicy(Qt.NoFocus)
        self.log_list.setSpacing(8)
        self.log_list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.log_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.log_stack.addWidget(self.empty_state)
        self.log_stack.addWidget(self.log_list)
        log_layout.addWidget(self.log_stack, 1)

        root.addWidget(log_card, 1)

        footer = QFrame(objectName="FooterBar")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(12, 8, 12, 8)
        footer_layout.setSpacing(10)

        self.lbl_footer_message = QLabel("Ready", objectName="FooterMessage")
        footer_layout.addWidget(self.lbl_footer_message, 1)

        self.sb_tracking = QLabel("Mode: stopped", objectName="StatusMeta")
        self.sb_keyboard = QLabel("Keyboard: 0", objectName="StatusMeta")
        self.sb_mouse = QLabel("Mouse: 0", objectName="StatusMeta")
        self.sb_buffer = QLabel("Stored: 0", objectName="StatusMeta")

        for label in (self.sb_tracking, self.sb_keyboard, self.sb_mouse, self.sb_buffer):
            footer_layout.addWidget(label, 0, Qt.AlignRight)

        root.addWidget(footer)

    def _create_empty_state(self) -> QWidget:
        empty = QFrame(objectName="EmptyState")
        layout = QVBoxLayout(empty)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignCenter)

        title = QLabel("No keys yet", objectName="EmptyTitle")
        title.setAlignment(Qt.AlignCenter)
        body = QLabel(
            "Press Start or use XButton1. Incoming events will fill this area.",
            objectName="EmptyBody",
        )
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignCenter)

        layout.addWidget(title)
        layout.addWidget(body)
        return empty

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self)
        self.tray.setToolTip(WINDOW_TITLE)
        self.tray.setIcon(self._build_tray_icon(self.key_tracker.is_tracking()))

        menu = QMenu()
        show_action = QAction("Show", self)
        show_action.triggered.connect(self._toggle_window_visibility)
        self.act_tray_toggle = QAction("Start Tracking", self)
        self.act_tray_toggle.triggered.connect(self.key_tracker.toggle_tracking)
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self.request_exit)

        menu.addAction(show_action)
        menu.addAction(self.act_tray_toggle)
        menu.addAction(quit_action)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_click)
        self.tray.show()

    def _build_tray_icon(self, is_tracking: bool) -> QIcon:
        pixmap = QPixmap(64, 64)
        pixmap.fill(Qt.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(COLORS["primary"]), 2))
        painter.setBrush(QColor(COLORS["surface"]))
        painter.drawRoundedRect(10, 10, 44, 44, 12, 12)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(COLORS["primary"]))
        painter.drawRoundedRect(20, 18, 8, 28, 4, 4)
        painter.drawRoundedRect(34, 18, 10, 8, 4, 4)
        painter.drawRoundedRect(34, 30, 10, 8, 4, 4)

        indicator_color = QColor("#22C55E" if is_tracking else "#EF4444")
        painter.setPen(QPen(QColor("#000000"), 3))
        painter.setBrush(indicator_color)
        painter.drawEllipse(41, 41, 14, 14)
        painter.end()
        return QIcon(pixmap)

    def _apply_styles(self) -> None:
        app = QApplication.instance()
        if app is not None and THEME_PATH.exists():
            app.setStyleSheet(THEME_PATH.read_text(encoding="utf-8"))

    def _connect_signals(self) -> None:
        self.btn_start.clicked.connect(self.key_tracker.start_tracking)
        self.btn_stop.clicked.connect(self.key_tracker.stop_tracking)
        self.btn_clear.clicked.connect(self._on_clear)
        self.btn_save.clicked.connect(self._on_save)

        self.key_tracker.key_pressed.connect(self._on_key_pressed)
        self.key_tracker.tracking_started.connect(self._on_started)
        self.key_tracker.tracking_stopped.connect(self._on_stopped)
        self.key_tracker.error_occurred.connect(self._on_error)

        self.auto_save_timer.timeout.connect(self._auto_save)

    def _start_auto_save(self) -> None:
        self.auto_save_timer.start(AUTO_SAVE_INTERVAL)

    def _sync_window_frame(self) -> None:
        maximized = self.isMaximized()
        margin = 0 if maximized else RESIZE_MARGIN
        self.root_layout.setContentsMargins(margin, margin, margin, margin)
        self.window_surface.setProperty("maximized", maximized)
        _repolish(self.window_surface)
        self.title_bar.sync_window_state(maximized)

    def _sync_tracking_ui(self, is_tracking: bool) -> None:
        state = "active" if is_tracking else "idle"

        self.title_bar.lbl_status.setText("ACTIVE" if is_tracking else "STOPPED")
        self.title_bar.lbl_status.setProperty("state", state)
        _repolish(self.title_bar.lbl_status)

        self.btn_start.setProperty("variant", "secondary" if is_tracking else "primary")
        self.btn_stop.setProperty("variant", "primary" if is_tracking else "secondary")
        _repolish(self.btn_start)
        _repolish(self.btn_stop)

        self.btn_start.setEnabled(not is_tracking)
        self.btn_stop.setEnabled(is_tracking)
        self.act_tray_toggle.setText("Stop Tracking" if is_tracking else "Start Tracking")
        self.sb_tracking.setText(f"Mode: {'active' if is_tracking else 'stopped'}")
        self.tray.setToolTip(f"{WINDOW_TITLE} ({'active' if is_tracking else 'stopped'})")
        self.tray.setIcon(self._build_tray_icon(is_tracking))

    def _sync_log_ui(self) -> None:
        self.log_stack.setCurrentWidget(self.log_list if self.log_entries else self.empty_state)
        self.lbl_event_total.setText(str(len(self.log_entries)))
        self.lbl_keyboard_total.setText(f"Keyboard {self.keyboard_count}")
        self.lbl_mouse_total.setText(f"Mouse {self.mouse_count}")

        self.sb_keyboard.setText(f"Keyboard: {self.keyboard_count}")
        self.sb_mouse.setText(f"Mouse: {self.mouse_count}")
        self.sb_buffer.setText(f"Stored: {len(self.log_entries)}")

    def _append_event_row(self, entry: str) -> None:
        row = EventRowWidget(entry)
        item = QListWidgetItem()
        item.setSizeHint(row.sizeHint())
        self.log_list.addItem(item)
        self.log_list.setItemWidget(item, row)
        self.log_list.scrollToBottom()

    def _remove_oldest_row(self) -> None:
        item = self.log_list.takeItem(0)
        if item is not None:
            del item

    def toggle_maximize_restore(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._sync_window_frame()

    def request_exit(self) -> None:
        self._is_exiting = True
        self.close()

    def _show_status_message(self, message: str) -> None:
        self.lbl_footer_message.setText(message)

    def _on_tray_click(self, reason) -> None:
        if reason == QSystemTrayIcon.Trigger:
            self._toggle_window_visibility()

    def _toggle_window_visibility(self) -> None:
        if self.isVisible() and not self.isMinimized():
            self.hide()
            return
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _on_key_pressed(self, entry: str) -> None:
        kind = _event_kind(entry)
        self.log_entries.append(entry)

        if kind == "mouse":
            self.mouse_count += 1
        else:
            self.keyboard_count += 1

        self._append_event_row(entry)

        if len(self.log_entries) > MAX_DISPLAY_ENTRIES:
            removed = self.log_entries.pop(0)
            if _event_kind(removed) == "mouse":
                self.mouse_count = max(0, self.mouse_count - 1)
            else:
                self.keyboard_count = max(0, self.keyboard_count - 1)
            self._remove_oldest_row()

        self._sync_log_ui()

    def _on_started(self) -> None:
        self._sync_tracking_ui(True)
        self._show_status_message("Tracking started")

    def _on_stopped(self) -> None:
        self._sync_tracking_ui(False)
        self._show_status_message("Tracking stopped")

    def _on_error(self, msg: str) -> None:
        self._show_status_message(f"Error: {msg}")
        QMessageBox.warning(self, "Error", msg)

    def _on_clear(self) -> None:
        self.log_entries.clear()
        self.keyboard_count = 0
        self.mouse_count = 0
        self.log_list.clear()
        clear_log_file()
        self._sync_log_ui()
        self._show_status_message("Cleared")

    def _on_save(self) -> None:
        if not self.log_entries:
            self._show_status_message("Nothing to save")
            return
        path = save_log(self.log_entries)
        self._show_status_message(f"Saved: {path}" if path else "Save failed")

    def _auto_save(self) -> None:
        if self.log_entries:
            save_log(self.log_entries)

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.WindowStateChange:
            self._sync_window_frame()
        super().changeEvent(event)

    def closeEvent(self, event) -> None:
        if not self._is_exiting:
            self.hide()
            event.ignore()
            return

        if self.log_entries:
            save_log(self.log_entries)
        self.key_tracker.stop()
        self.auto_save_timer.stop()
        self.tray.hide()
        self.tray.deleteLater()
        event.accept()
        app = QApplication.instance()
        if app is not None:
            app.quit()


def main() -> None:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setFont(QFont(APP_FONT_FAMILY, APP_FONT_SIZE))

    window = KeyTrackerWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
