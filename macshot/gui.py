"""Tkinter front end for the text grab: one control, one job."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import messagebox, ttk

from . import capture
from .textgrab import CaptureBusy, TextGrabError, grab_text

#: Start the selection immediately on launch, like pressing the hotkey.
#: Set to False if you prefer to click the button first.
AUTO_START = True


class MacShotApp:
    """A small window around :func:`textgrab.grab_text`."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.busy = False

        root.title("MacShot")
        root.geometry("480x250")
        root.minsize(420, 220)
        root.protocol("WM_DELETE_WINDOW", root.destroy)
        root.bind("<Command-n>", lambda _event: self.grab())
        root.bind("<Return>", lambda _event: self.grab())

        self.status_var = tk.StringVar(value="Ready.")
        self._build()

    def _build(self) -> None:
        outer = ttk.Frame(self.root, padding=20)
        outer.pack(fill="both", expand=True)

        ttk.Label(
            outer,
            text="MacShot",
            font=("TkDefaultFont", 20, "bold"),
        ).pack(anchor="w")

        ttk.Label(
            outer,
            text=(
                "Select an area and its text is copied to the clipboard.\n"
                "Press Space to pick a window, Esc to cancel. "
                "Global hotkey: \u2303\u21e74 "
                "(install once with bin/install-hotkey)."
            ),
            wraplength=430,
            justify="left",
        ).pack(anchor="w", pady=(6, 16))

        self.capture_button = ttk.Button(
            outer,
            text="Copy text from screen  (\u2303\u21e74)",
            command=self.grab,
        )
        self.capture_button.pack(fill="x")

        ttk.Label(
            outer,
            textvariable=self.status_var,
            wraplength=430,
            justify="left",
        ).pack(anchor="w", pady=(16, 0))

    # -- grab ------------------------------------------------------------
    def grab(self) -> None:
        if self.busy:
            return

        self.busy = True
        self.capture_button.state(["disabled"])
        self.status_var.set("Select an area...")
        self.root.withdraw()

        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        try:
            text = grab_text()
        except capture.CaptureCancelled:
            self.root.after(0, self._cancelled)
        except CaptureBusy:
            self.root.after(0, self._already_open)
        except (capture.CaptureError, TextGrabError) as exc:
            self.root.after(0, self._failed, exc)
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            self.root.after(0, self._failed, exc)
        else:
            self.root.after(0, self._succeeded, text)

    def _restore_window(self) -> None:
        self.busy = False
        self.capture_button.state(["!disabled"])
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.root.attributes("-topmost", True)
        self.root.after(400, lambda: self.root.attributes("-topmost", False))

    def _succeeded(self, text: str) -> None:
        self._restore_window()
        if text:
            self.status_var.set(
                f"Copied {len(text)} characters to the clipboard."
            )
        else:
            self.status_var.set("No text found in that selection.")

    def _cancelled(self) -> None:
        self._restore_window()
        self.status_var.set("Cancelled.")

    def _already_open(self) -> None:
        self._restore_window()
        self.status_var.set("A selection is already open.")

    def _failed(self, exc: Exception) -> None:
        self._restore_window()
        self.status_var.set("Could not read the text on screen.")

        message = str(exc)
        hint = getattr(exc, "hint", None)
        if hint:
            message = f"{message}\n\n{hint}"
            if "Audio Recording" in hint:
                if messagebox.askyesno(
                    "Screen Recording permission",
                    message + "\n\nOpen System Settings now?",
                    parent=self.root,
                ):
                    capture.open_screen_recording_settings()
                return
        messagebox.showerror("MacShot", message, parent=self.root)


def main() -> int:
    root = tk.Tk()
    app = MacShotApp(root)
    if AUTO_START:
        root.withdraw()
        root.after(150, app.grab)
    root.mainloop()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
