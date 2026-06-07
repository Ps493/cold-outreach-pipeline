"""
logger.py — Centralized logging configuration.

Uses Python's built-in logging module with:
- Color-coded output for terminal readability
- Stage-prefixed messages (e.g. [Ocean], [Prospeo])
- File handler to persist logs to outreach.log
"""

import logging
import sys
from pathlib import Path

# ANSI escape codes for terminal colors
COLORS = {
    "DEBUG":    "\033[36m",   # Cyan
    "INFO":     "\033[32m",   # Green
    "WARNING":  "\033[33m",   # Yellow
    "ERROR":    "\033[31m",   # Red
    "CRITICAL": "\033[35m",   # Magenta
    "RESET":    "\033[0m",
}


class ColorFormatter(logging.Formatter):
    """Formatter that adds ANSI colors to log level names in terminal output."""

    def format(self, record: logging.LogRecord) -> str:
        color = COLORS.get(record.levelname, COLORS["RESET"])
        reset = COLORS["RESET"]
        record.levelname = f"{color}{record.levelname:<8}{reset}"
        return super().format(record)


def get_logger(name: str) -> logging.Logger:
    """
    Returns a named logger configured with:
    - Colored StreamHandler → stdout
    - Plain FileHandler   → outreach.log (append mode)

    Usage:
        from logger import get_logger
        log = get_logger(__name__)
        log.info("[Ocean] Found 12 companies")
    """
    logger = logging.getLogger(name)

    # Avoid duplicate handlers if get_logger is called multiple times
    if logger.handlers:
        return logger

    logger.setLevel(logging.DEBUG)

    # ── Terminal handler ──────────────────────────────────────────────────────
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_fmt = ColorFormatter(
        fmt="%(asctime)s  %(levelname)s  %(message)s",
        datefmt="%H:%M:%S",
    )
    console_handler.setFormatter(console_fmt)

    # ── File handler ──────────────────────────────────────────────────────────
    log_path = Path("outreach.log")
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_fmt = logging.Formatter(
        fmt="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler.setFormatter(file_fmt)

    logger.addHandler(console_handler)
    logger.addHandler(file_handler)

    return logger
