"""Reacting to termination signals while a GUI toolkit owns the main thread.

Python runs signal handlers only when the main thread executes Python code.
In window mode the main thread sits inside Qt's/Cocoa's native event loop,
so a normal SIGTERM handler (``--stop``) would never run and the running
session would be lost. ``call_on_termination`` uses ``signal.set_wakeup_fd``:
the C-level handler writes the signal number to a pipe immediately, and a
helper thread reading that pipe runs the callback (save, then close window).
"""

import os
import signal
import threading
from typing import Callable, Iterable, Optional

DEFAULT_SIGNALS = tuple(s for s in (getattr(signal, "SIGTERM", None), getattr(signal, "SIGINT", None),
                                    getattr(signal, "SIGHUP", None)) if s is not None)


def call_on_termination(callback: Callable[[int], None], signals: Optional[Iterable[int]] = None) -> bool:
    """Run ``callback(signum)`` in a helper thread on the first termination
    signal. Must be called from the main thread. Returns False where not
    supported (Windows), where the caller should rely on the window closing."""
    if os.name == "nt" or threading.current_thread() is not threading.main_thread():
        return False
    wanted = set(int(s) for s in (signals or DEFAULT_SIGNALS))
    read_fd, write_fd = os.pipe()
    os.set_blocking(write_fd, False)
    signal.set_wakeup_fd(write_fd)
    for signum in wanted:
        signal.signal(signum, lambda *_: None)  # handled by the thread below

    def watch():
        while True:
            try:
                data = os.read(read_fd, 64)
            except OSError:
                return
            for signum in data:
                if signum in wanted:
                    callback(signum)
                    return

    threading.Thread(target=watch, name="termination-watch", daemon=True).start()
    return True
