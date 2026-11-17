"""Time formatting / parsing helpers shared by the engine and storage layers."""

from datetime import datetime


def format_seconds(seconds: float) -> str:
    """Format a duration in seconds as ``HH:MM:SS`` (rounded, never negative)."""
    total_sec = max(0, int(round(seconds)))
    hrs = total_sec // 3600
    rem = total_sec % 3600
    mins = rem // 60
    secs = rem % 60
    return f"{hrs:02d}:{mins:02d}:{secs:02d}"


def parse_hhmmss(val: str) -> float:
    """Parse ``HH:MM:SS`` or ``MM:SS`` into seconds. Invalid input yields ``0.0``."""
    if not val or not isinstance(val, str):
        return 0.0
    parts = val.strip().split(":")
    if len(parts) == 3:
        try:
            return float(int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2]))
        except ValueError:
            return 0.0
    elif len(parts) == 2:
        try:
            return float(int(parts[0]) * 60 + int(parts[1]))
        except ValueError:
            return 0.0
    return 0.0


def get_current_date() -> str:
    """Today's date as ``YYYY-MM-DD``."""
    return datetime.now().strftime("%Y-%m-%d")


def get_current_timestamp() -> str:
    """Current local time as ``YYYY-MM-DD HH:MM:SS``."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
