"""Select an area of the screen, read its text, put it on the clipboard.

The pieces are all native:

* ``screencapture -i`` for the selection (same UI as Cmd+Shift+4),
* Vision (``tools/MacShotOCR.swift``) for text recognition,
* ``pbcopy`` for the clipboard.
"""

from __future__ import annotations

import fcntl
import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .capture import capture_region_to

PBCOPY = "/usr/bin/pbcopy"
OCR_ENV = "MACSHOT_OCR"
OCR_TIMEOUT_SECONDS = 60

#: Where ``bin/install-hotkey`` puts the compiled recognition helper.
DEFAULT_OCR_PATH = (
    Path.home() / "Library" / "Application Support" / "MacShot" / "bin" / "MacShotOCR"
)

#: Scratch folder for the selection.  ``screencapture`` refuses some system
#: temp paths, so keep the image in a normal user folder and delete it after
#: recognition.
CACHE_DIR = Path.home() / "Library" / "Application Support" / "MacShot" / "cache"

#: Held while a grab runs, by the hotkey and the window alike.
LOCK_PATH = (
    Path.home() / "Library" / "Application Support" / "MacShot" / "hotkey.lock"
)


class CaptureBusy(Exception):
    """Another grab is already running."""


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
            encoding="utf-8",
            check=False,
            timeout=OCR_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise TextGrabError("Text recognition timed out.") from exc
    except OSError as exc:
        raise TextGrabError(f"Could not run the recognition helper: {exc}") from exc

    if proc.returncode != 0:
        detail = (proc.stderr or "").strip() or "unknown error"
        raise TextGrabError(f"Text recognition failed: {detail}")

    return proc.stdout.strip("\n")


def copy_to_clipboard(text: str) -> None:
    """Put ``text`` on the pasteboard."""
    # pbcopy decodes its input according to the locale, and launchd sets none.
    # LC_ALL would override LC_CTYPE, so drop it.
    environment = {**os.environ, "LC_CTYPE": "UTF-8"}
    environment.pop("LC_ALL", None)
    try:
        subprocess.run(
            [PBCOPY],
            input=text.encode("utf-8"),
            check=True,
            capture_output=True,
            env=environment,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise TextGrabError(f"Could not copy to the clipboard: {exc}") from exc


def _selection_path() -> Path:
    """Scratch PNG path inside the cache folder, clearing earlier leftovers."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    for stale in CACHE_DIR.glob("selection-*.png"):
        stale.unlink(missing_ok=True)
    return CACHE_DIR / f"selection-{os.getpid()}.png"


@contextmanager
def _grab_lock() -> Iterator[None]:
    """Allow one grab at a time across all MacShot processes."""
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK_PATH, "w", encoding="utf-8") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise CaptureBusy("A selection is already open.") from exc
        yield


def grab_text() -> str:
    """Run the selection, recognize the text and copy it to the clipboard.

    Returns the copied text.  A selection without text returns ``""`` and
    leaves the clipboard untouched.  Raises ``CaptureCancelled`` when the user
    presses Esc, :class:`CaptureBusy` when another grab is running, and
    :class:`TextGrabError` when recognition cannot run.
    """
    with _grab_lock():
        image = _selection_path()
        try:
            capture_region_to(image)
            text = recognize_text(image)
        finally:
            image.unlink(missing_ok=True)

        if text:
            copy_to_clipboard(text)
    return text
