"""Select an area of the screen, read its text, put it on the clipboard.

The pieces are all native:

* ``screencapture -i`` for the selection (same UI as Cmd+Shift+4),
* Vision (``tools/MacShotOCR.swift``) for text recognition,
* ``pbcopy`` for the clipboard.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .capture import capture_region_to

PBCOPY = "/usr/bin/pbcopy"
OCR_ENV = "MACSHOT_OCR"

#: Where ``bin/install-hotkey`` puts the compiled recognition helper.
DEFAULT_OCR_PATH = (
    Path.home() / "Library" / "Application Support" / "MacShot" / "bin" / "MacShotOCR"
)

#: Scratch folder for the selection.  ``screencapture`` refuses some system
#: temp paths, so keep the image in a normal user folder and delete it after
#: recognition.
CACHE_DIR = Path.home() / "Library" / "Application Support" / "MacShot" / "cache"


class TextGrabError(RuntimeError):
    """Recognition could not run (helper missing or failed)."""

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message)
        self.hint = hint


def ocr_binary() -> Path:
    """Path of the recognition helper, honouring ``MACSHOT_OCR``."""
    override = os.environ.get(OCR_ENV)
    if override:
        return Path(override)
    return DEFAULT_OCR_PATH


def recognize_text(image: str | Path) -> str:
    """Return the text Vision finds in ``image`` (empty when there is none)."""
    binary = ocr_binary()
    if not binary.exists():
        raise TextGrabError(
            "The text recognition helper is not installed.",
            hint="Run bin/install-hotkey to build it, then try again.",
        )

    try:
        proc = subprocess.run(
            [str(binary), str(image)],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        raise TextGrabError(f"Could not run the recognition helper: {exc}") from exc

    if proc.returncode != 0:
        detail = (proc.stderr or "").strip() or "unknown error"
        raise TextGrabError(f"Text recognition failed: {detail}")

    return proc.stdout.strip("\n")


def copy_to_clipboard(text: str) -> None:
    """Put ``text`` on the pasteboard."""
    try:
        subprocess.run(
            [PBCOPY],
            input=text.encode("utf-8"),
            check=True,
            capture_output=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise TextGrabError(f"Could not copy to the clipboard: {exc}") from exc


def _selection_path() -> Path:
    """Scratch PNG path inside the cache folder, clearing earlier leftovers."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    for stale in CACHE_DIR.glob("selection-*.png"):
        stale.unlink(missing_ok=True)
    return CACHE_DIR / f"selection-{os.getpid()}.png"


def grab_text() -> str:
    """Run the selection, recognize the text and copy it to the clipboard.

    Returns the copied text.  A selection without text returns ``""`` and
    leaves the clipboard untouched.  Raises ``CaptureCancelled`` when the user
    presses Esc, and :class:`TextGrabError` when recognition cannot run.
    """
    image = _selection_path()
    try:
        capture_region_to(image)
        text = recognize_text(image)
    finally:
        image.unlink(missing_ok=True)

    if text:
        copy_to_clipboard(text)
    return text
