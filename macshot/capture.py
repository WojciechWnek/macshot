"""Interactive selection - the native ``Cmd+Shift+4`` flow.

MacShot does not implement screen capture itself.  It runs::

    screencapture -i <path>

which is the same macOS service behind ``Cmd+Shift+4``:

* drag to select a region
* press Space to switch to window selection
* press Esc to cancel
"""

from __future__ import annotations

import subprocess
from pathlib import Path

SCREENCAPTURE = "/usr/sbin/screencapture"
OPEN = "/usr/bin/open"

SCREEN_RECORDING_SETTINGS_URL = (
    "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"
)

#: stderr text that means macOS privacy controls (TCC) refused the capture.
_TCC_MARKERS = (
    "not authorized",
    "screen recording",
    "declined",
)
#: stderr text that means a real failure rather than a cancelled selection.
_FAILURE_MARKERS = _TCC_MARKERS + (
    "permission",
    "denied",
    "could not create image",
    "cannot write",
    "failed",
    "error",
)


class CaptureError(RuntimeError):
    """The capture failed for a reason other than the user cancelling."""

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message)
        self.hint = hint


class CaptureCancelled(Exception):
    """The user pressed Esc or dismissed the native selection UI."""


def capture_region_to(path: str | Path) -> Path:
    """Run the interactive selection and write a PNG to ``path``.

    Raises :class:`CaptureCancelled` if the user presses Esc, and
    :class:`CaptureError` for real failures.
    """
    image = Path(path)
    image.parent.mkdir(parents=True, exist_ok=True)
    return _capture_to(image)


def _capture_to(path: Path) -> Path:
    command = [SCREENCAPTURE, "-i", str(path)]

    try:
        proc = subprocess.run(command, capture_output=True, text=True, check=False)
    except FileNotFoundError as exc:
        raise CaptureError(
            "Could not find screencapture. Is this macOS?"
        ) from exc

    written = path.exists() and path.stat().st_size > 0
    if written:
        return path

    if path.exists():
        path.unlink(missing_ok=True)

    stderr = (proc.stderr or "").strip()
    lowered = stderr.lower()

    if any(marker in lowered for marker in _TCC_MARKERS):
        raise CaptureError(
            f"macOS blocked the screenshot: {stderr}",
            hint=(
                "Open System Settings -> Privacy & Security -> Screen & System "
                "Audio Recording and enable the app running MacShot, then try "
                "again."
            ),
        )
    if any(marker in lowered for marker in _FAILURE_MARKERS):
        raise CaptureError(f"screencapture failed: {stderr}")

    raise CaptureCancelled(stderr or "Selection cancelled.")


def open_screen_recording_settings() -> None:
    subprocess.run([OPEN, SCREEN_RECORDING_SETTINGS_URL], check=False)
