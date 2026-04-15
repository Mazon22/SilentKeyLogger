"""
Вспомогательные утилиты для приложения KeyTracker.
"""

import os
from datetime import datetime
from config import LOG_FILE


def save_log(entries: list[str], filename: str = None) -> str:
    """Сохраняет список записей в файл лога."""
    if filename is None:
        filename = LOG_FILE
    if not entries:
        return ""
    try:
        with open(filename, "w", encoding="utf-8") as f:
            f.write("=== Лог нажатий клавиш ===\n")
            f.write(f"Дата создания: {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}\n")
            f.write(f"Всего записей: {len(entries)}\n")
            f.write("=" * 40 + "\n\n")
            for entry in entries:
                f.write(entry + "\n")
        return os.path.abspath(filename)
    except Exception as e:
        print(f"Ошибка сохранения лога: {e}")
        return ""


def load_log(filename: str = None) -> list[str]:
    """Загружает записи из файла лога."""
    if filename is None:
        filename = LOG_FILE
    if not os.path.exists(filename):
        return []
    try:
        with open(filename, "r", encoding="utf-8") as f:
            lines = f.readlines()
            entries = []
            in_entries = False
            for line in lines:
                if line.startswith("=" * 40):
                    in_entries = True
                    continue
                if in_entries and line.strip():
                    entries.append(line.strip())
            return entries
    except Exception as e:
        print(f"Ошибка загрузки лога: {e}")
        return []


def clear_log_file(filename: str = None) -> bool:
    """Удаляет файл лога."""
    if filename is None:
        filename = LOG_FILE
    try:
        if os.path.exists(filename):
            os.remove(filename)
        return True
    except Exception as e:
        print(f"Ошибка удаления лога: {e}")
        return False
