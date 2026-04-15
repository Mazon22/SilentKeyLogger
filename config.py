"""Application configuration for the Key Tracker desktop UI."""

LOG_FILE = "keylog.txt"
AUTO_SAVE_INTERVAL = 30000

WINDOW_TITLE = "Key Tracker"
WINDOW_WIDTH = 980
WINDOW_HEIGHT = 680
WINDOW_MIN_WIDTH = 820
WINDOW_MIN_HEIGHT = 560

COLORS = {
    "background": "#000000",
    "background_elevated": "#050505",
    "surface": "#0A0A0A",
    "surface_alt": "#111111",
    "surface_hover": "#151515",
    "surface_pressed": "#1D1D1D",
    "primary": "#FFFFFF",
    "primary_hover": "#F2F2F2",
    "primary_pressed": "#DDDDDD",
    "primary_soft": "rgba(255, 255, 255, 0.08)",
    "success": "#FFFFFF",
    "warning": "#D0D0D0",
    "error": "#C8C8C8",
    "text": "#FFFFFF",
    "text_soft": "#F2F2F2",
    "text_muted": "#B0B0B0",
    "text_dim": "#6E6E6E",
    "border": "#1F1F1F",
    "border_strong": "#2B2B2B",
}

APP_FONT_FAMILY = "Segoe UI"
APP_FONT_SIZE = 10
TITLE_FONT_FAMILY = "Segoe UI Semibold"
KEY_DISPLAY_FONT_FAMILY = "Cascadia Code"
KEY_DISPLAY_FONT_SIZE = 12

MAX_DISPLAY_ENTRIES = 1000
