"""A notification popup drawn by the app itself.

Fallback for desktops without a notification service (no
org.freedesktop.Notifications on D-Bus, e.g. minimal VM desktops). Shows a
small always-on-top box in the top-right corner that doesn't take keyboard
focus and closes after a few seconds or when clicked.

Run as ``python -m tasktimer.notifications.popup --title T --body B``.
Prints ``POPUP_SHOWN`` once visible. Uses Qt (via QtPy, installed with the
window backend) or, failing that, tkinter. Imports nothing else from the app.
"""

import argparse
import sys

WIDTH = 360
MARGIN = 16
BG = "#1e293b"
FG = "#f8fafc"
MUTED = "#cbd5e1"
ACCENT = "#3b82f6"


def _show_qt(title: str, body: str, seconds: float) -> None:
    from qtpy import QtCore, QtWidgets

    Qt = QtCore.Qt
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    flags = Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
    box = QtWidgets.QFrame(None, flags)
    box.setAttribute(Qt.WA_ShowWithoutActivating)
    box.setObjectName("box")
    box.setStyleSheet(
        f"#box {{ background: {BG}; border: 1px solid #334155; border-left: 4px solid {ACCENT}; border-radius: 8px; }}"
        f"QLabel {{ background: transparent; }}"
    )
    layout = QtWidgets.QVBoxLayout(box)
    layout.setContentsMargins(16, 12, 16, 14)
    app_label = QtWidgets.QLabel("Task Timer")
    app_label.setStyleSheet(f"color: {ACCENT}; font-size: 11px; font-weight: bold;")
    title_label = QtWidgets.QLabel(title)
    title_label.setStyleSheet(f"color: {FG}; font-size: 15px; font-weight: bold;")
    body_label = QtWidgets.QLabel(body)
    body_label.setWordWrap(True)
    body_label.setStyleSheet(f"color: {MUTED}; font-size: 13px;")
    for w in (app_label, title_label, body_label):
        layout.addWidget(w)
    box.setFixedWidth(WIDTH)
    box.adjustSize()

    screen = app.primaryScreen().availableGeometry()
    box.move(screen.x() + screen.width() - box.width() - MARGIN, screen.y() + MARGIN)
    box.mousePressEvent = lambda event: app.quit()
    box.show()
    print("POPUP_SHOWN", flush=True)
    QtCore.QTimer.singleShot(int(seconds * 1000), app.quit)
    app.exec_() if hasattr(app, "exec_") else app.exec()


def _show_tk(title: str, body: str, seconds: float) -> None:
    import tkinter as tk

    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.configure(bg=BG, highlightthickness=1, highlightbackground="#334155")
    tk.Label(root, text="Task Timer", bg=BG, fg=ACCENT, font=("TkDefaultFont", 9, "bold"), anchor="w").pack(fill="x", padx=16, pady=(12, 0))
    tk.Label(root, text=title, bg=BG, fg=FG, font=("TkDefaultFont", 12, "bold"), anchor="w").pack(fill="x", padx=16)
    tk.Label(root, text=body, bg=BG, fg=MUTED, wraplength=WIDTH - 32, justify="left", anchor="w").pack(fill="x", padx=16, pady=(2, 14))
    root.update_idletasks()
    x = root.winfo_screenwidth() - max(WIDTH, root.winfo_reqwidth()) - MARGIN
    root.geometry(f"{WIDTH}x{root.winfo_reqheight()}+{x}+{MARGIN}")
    root.bind("<Button-1>", lambda event: root.destroy())
    root.after(int(seconds * 1000), root.destroy)
    root.update()
    print("POPUP_SHOWN", flush=True)
    root.mainloop()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--title", required=True)
    parser.add_argument("--body", default="")
    parser.add_argument("--seconds", type=float, default=10)
    args = parser.parse_args(argv)
    errors = []
    for label, show in (("qt", _show_qt), ("tk", _show_tk)):
        try:
            show(args.title, args.body, args.seconds)
            return 0
        except Exception as exc:  # ImportError, no display, ...
            errors.append(f"{label}: {type(exc).__name__}: {exc}")
    print("; ".join(errors), file=sys.stderr, flush=True)
    return 1


if __name__ == "__main__":
    sys.exit(main())
