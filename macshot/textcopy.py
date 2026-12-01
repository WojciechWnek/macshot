"""Text grab used by the global hotkey.

No window and no Dock icon: select an area, and its text lands on the
clipboard.  Success and cancel are silent.  A failure, or a selection without
text, plays an error sound and posts a notification.  Details are written to
stderr, which the LaunchAgent redirects to ``~/Library/Logs/MacShot.log``.
"""

from __future__ import annotations

import subprocess
import sys
import traceback
from datetime import datetime

from .capture import CaptureCancelled, CaptureError
from .textgrab import CaptureBusy, TextGrabError, grab_text

AFPLAY = "/usr/bin/afplay"
OSASCRIPT = "/usr/bin/osascript"
ALERT_SOUND = "/System/Library/Sounds/Basso.aiff"

#: The message arrives as an argument, so it is never parsed as AppleScript.
_NOTIFY_SCRIPT = (
    "on run argv",
    'display notification (item 1 of argv) with title "MacShot"',
    "end run",
)


def _log(message: str) -> None:
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"{stamp} MacShot: {message}", file=sys.stderr, flush=True)


def _alert(message: str) -> None:
    """Tell the user a grab copied nothing.  A failed alert is only logged."""
    notify = [OSASCRIPT]
    for line in _NOTIFY_SCRIPT:
        notify += ["-e", line]
    notify.append(message)

    # Notifications can be switched off in System Settings; the sound remains.
    for command in (notify, [AFPLAY, ALERT_SOUND]):
        try:
            proc = subprocess.run(
                command, capture_output=True, check=False, timeout=10
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            _log(f"could not alert: {exc}")
        else:
            if proc.returncode != 0:
                _log(f"could not alert: {command[0]} exited {proc.returncode}")


def main() -> int:
    try:
        text = grab_text()
    except (CaptureCancelled, CaptureBusy):
        return 0
    except (CaptureError, TextGrabError) as exc:
        message = str(exc)
        hint = getattr(exc, "hint", None)
        if hint:
            message = f"{message} {hint}"
        _log(message)
        _alert(message)
        return 1
    except Exception as exc:  # noqa: BLE001 - logged and reported
        _log(f"unexpected error:\n{traceback.format_exc()}")
        _alert(f"Unexpected error: {exc}")
        return 1

    if text:
        _log(f"copied {len(text)} characters")
    else:
        _log("no text found in the selection")
        _alert("No text found in that selection.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
