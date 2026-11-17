"""Desktop notifications.

- ``senders``  - sends a system notification (Linux D-Bus / notify-send / gdbus,
                 macOS osascript, Windows PowerShell)
- ``reminder`` - decides when to notify (every full hour of a running session)
                 and runs the background check (``ReminderService``)
"""

from .reminder import HourlyReminder, ReminderService, start_reminders
from .senders import available_methods, send_notification

__all__ = ["HourlyReminder", "ReminderService", "available_methods", "send_notification", "start_reminders"]
