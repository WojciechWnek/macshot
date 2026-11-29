"""Silent text grab used by the global hotkey.

No window, no Dock icon, no notification: select an area, and its text lands
on the clipboard.  Anything that goes wrong is written to stderr, which the
LaunchAgent redirects to ``/tmp/macshot-hotkey.log``.
"""

from __future__ import annotations

import fcntl
import sys
from pathlib import Path

from .capture import CaptureCancelled, CaptureError
from .textgrab import TextGrabError, grab_text

LOCK_PATH = (
    Path.home() / "Library" / "Application Support" / "MacShot" / "hotkey.lock"
)


def _log(message: str) -> None:
    print(f"MacShot: {message}", file=sys.stderr, flush=True)


def _acquire_lock():
    """Return an open, locked file handle, or ``None`` if one is already held.

    Prevents a second hotkey press from starting another selection while the
    first one is still open.
    """
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    handle = open(LOCK_PATH, "w", encoding="utf-8")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def main() -> int:
    lock = _acquire_lock()
    if lock is None:
        return 0

    try:
        text = grab_text()
    except CaptureCancelled:
        return 0
    except (CaptureError, TextGrabError) as exc:
        message = str(exc)
        hint = getattr(exc, "hint", None)
        if hint:
            message = f"{message} {hint}"
        _log(message)
        return 1
    except Exception as exc:  # noqa: BLE001 - only logged, never shown
        _log(str(exc))
        return 1
    finally:
        lock.close()

    if text:
        _log(f"copied {len(text)} characters")
    else:
        _log("no text found in the selection")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
