# AGENTS.md

Guidance for AI agents and humans working on MacShot.

## What this project is

MacShot is a single-purpose macOS app: select an area of the screen and copy
the text in it to the clipboard. It uses the native **⌘⇧4** selection UI
(`/usr/sbin/screencapture -i`), Apple's Vision framework for text recognition,
and `pbcopy` for the clipboard. No image is saved.

There is no custom screen-capture or OCR pipeline, and no third-party runtime
dependency.

## Behavior contract

Do not change these without an explicit request:

1. **Interactive selection only.** Drag a region, Space toggles window mode,
   Esc cancels. This is `screencapture -i`.
2. **Clipboard is the output.** Recognized text goes to the pasteboard; no
   screenshot file is kept. Cancel or no text → clipboard untouched. In hotkey
   mode success and cancel are silent; a failure or no text plays an error sound
   and posts a notification.
3. **Native defaults.** Sound on, cursor excluded, window shadow included.
   That means: do **not** pass `-x`, `-C`, or `-o`.
4. **Window hides during selection**, then reappears with a short result
   message. Cancelling also returns the window.
5. **Auto-start on launch.** `AUTO_START` in `macshot/gui.py` starts the
   selection immediately. Keep it unless asked to change the launch behavior.
6. **Global hotkey: Control+Shift+4.** A LaunchAgent runs
   `tools/MacShotHotkey.swift`, which registers the shortcut with Carbon and
   executes `MACSHOT_COMMAND`. By default that is `bin/macshot-copy-text`
   (no window). Install with `--gui` to run `bin/macshot` instead.

## Golden rules

- Use the native tool for the native job: `screencapture -i` for capture,
  Vision for OCR, `pbcopy` for the clipboard. Never reimplement capture or
  recognition with a library.
- Never build shell command strings. Pass argv lists to `subprocess.run`.
  Never use `shell=True`.
- Do not add capture modes, delay pickers, format pickers, previews, image
  post-processing, or text editing. This app grabs text and quits.
- **Do not add tests unless explicitly asked.** The user asked for the test
  suite to be deleted and for no testing at this time.
- Do not add telemetry, network calls, or background services beyond the
  hotkey listener.

## Architecture map

| File | Responsibility |
| --- | --- |
| `macshot/capture.py` | `screencapture -i`, temp-path capture, cancel/error mapping |
| `macshot/textgrab.py` | Grab lock, temp image, Vision OCR helper, `pbcopy`, `grab_text()` |
| `macshot/textcopy.py` | Hotkey entry point; alerts; timestamped log to stderr |
| `macshot/gui.py` | Tkinter window, auto-start, worker thread, result/error UI |
| `macshot/__main__.py` | `python -m macshot` entry point |
| `tools/MacShotHotkey.swift` | Carbon `RegisterEventHotKey`; Ctrl+Shift+4 → `MACSHOT_COMMAND` |
| `tools/MacShotOCR.swift` | Vision `VNRecognizeTextRequest`; text to stdout |
| `bin/install-hotkey` | Compiles both helpers and installs/loads the LaunchAgent |
| `bin/uninstall-hotkey` | Removes the LaunchAgent and binaries |
| `bin/macshot-copy-text` | Shell shim that runs `python -m macshot.textcopy` |

Flow:

```
hotkey launch → (GUI hides) → screencapture -i <cache png>
       → Vision OCR → pbcopy → cache png deleted
       → Esc: no clipboard change
       → error: log + alert (hotkey path) or message box (GUI path)
```

## Native contract: `screencapture -i`

- `-i` opens the interactive selection UI: drag for a region, Space for a
  window, Esc to cancel.
- Do not pass `-x` — the keyboard shortcut plays the shutter sound.
- Do not pass `-C` — the keyboard shortcut does not include the cursor.
- Do not pass `-o` — window captures keep their shadow by default.
- A non-dot-prefixed file argument is required; the caller supplies a `.png`
  path in `~/Library/Application Support/MacShot/cache/` (screencapture can
  refuse system temp paths), deleted right after recognition.
- **Exit codes are not reliable.** Verify that the output file exists and has a
  non-zero size.
- Cancelling leaves no file. Remove a zero-byte file if one appears, then raise
  `CaptureCancelled`.
- If stderr reports a privacy refusal, raise `CaptureError` with the System
  Settings hint. Only treat `not authorized`, `screen recording` and `declined`
  as TCC. `permission denied`, `could not create image` and `cannot write` are
  not proof of a TCC denial — report them as failures without blaming Screen
  Recording. Always keep the raw stderr visible.
- Two interactive captures cannot run simultaneously. `grab_text()` holds a
  `flock` on `~/Library/Application Support/MacShot/hotkey.lock` for both the
  hotkey and the window, and raises `CaptureBusy` when it is taken. This also
  keeps one run from deleting another's scratch image.

## Vision OCR

- `tools/MacShotOCR.swift` takes one image path and prints recognized lines to
  stdout. It uses `VNRecognizeTextRequest` with `.accurate` recognition,
  `automaticallyDetectsLanguage` on macOS 13+, and language correction **off**
  because it rewrites code.
- Output must keep the layout in the screenshot (requested so code such as
  Python pastes with its indentation). Observations are grouped into visual rows
  (vertical overlap above half the shorter box, measured against the row's first
  box), then laid out on a character grid using word boxes:
  - indentation is relative to the leftmost text in the selection;
  - separately detected pieces on a row are spaced by position, using spaces,
    never tabs;
  - extra spaces between words inside a piece are added only when the text looks
    fixed-width (`fixedWidthLimit`, an empirical threshold);
  - larger vertical steps become blank lines.
- Cyrillic/Greek lookalikes are mapped to Latin only in words that also contain
  ASCII letters. Do not add other rewriting of the recognized characters.
- `pbcopy` is run with `LC_CTYPE=UTF-8` so it does not depend on the launchd
  environment's locale.
- `MACSHOT_OCR` overrides the helper path; otherwise use
  `~/Library/Application Support/MacShot/bin/MacShotOCR`.
- Empty output means no text; do not overwrite the clipboard in that case.

## Global hotkey (Carbon)

- `tools/MacShotHotkey.swift` registers Ctrl+Shift+4 with
  `RegisterEventHotKey` and runs the path in `MACSHOT_COMMAND`.
- The installer builds it into a tiny app bundle, `~/Applications/MacShot.app`
  (`CFBundleIdentifier com.macshot.listener`, `LSUIElement`), ad-hoc signs it,
  and registers it with LaunchServices. The LaunchAgent runs the bundle's
  executable.
- **Why a bundle:** TCC attributes `screencapture` to the launchd job's main
  executable. A bare ad-hoc binary is denied by policy without a prompt
  (`authValue=0, authReason=5`) and cannot be granted in System Settings. Only
  a signed app with a bundle identifier can hold a Screen Recording grant.
- Recompiling changes the code hash and invalidates the grant, so the installer
  only rebuilds when a Swift source's SHA-256 differs from the one stored in
  `~/Library/Application Support/MacShot/build/`, and only re-signs when the
  code or bundle changed.
- At startup the listener logs `CGPreflightScreenCaptureAccess()` and calls
  `CGRequestScreenCaptureAccess()` when access is missing. The hotkey is
  registered either way.
- Verify attribution with:

  ```sh
  /usr/bin/log show --last 5m --style compact \
    --predicate 'process == "tccd" AND eventMessage CONTAINS "AUTHREQ"' |
    grep -A1 kTCCServiceScreenCapture
  ```

  The `AUTHREQ_SUBJECT` should be `com.macshot.listener` and the result
  `authValue=2` after granting.
- The installer chooses the action:
  - `./bin/install-hotkey` → `bin/macshot-copy-text` (no window, default)
  - `./bin/install-hotkey --gui` → `bin/macshot` (opens the app window)
- Carbon hotkeys do **not** require Accessibility permission. Do not replace
  this with a `CGEventTap` (which does) unless explicitly asked.
- Carbon delivers hotkey events only while the main thread runs its application
  event loop. `RunApplicationEventLoop` is hidden from Swift headers on 64-bit,
  so it is bound with `@_silgen_name`. `RunCurrentEventLoop` compiles but does
  **not** dispatch hotkeys in a bare CLI — do not use it here.
- The listener must run in the user's Aqua session. The installer bootstraps it
  into `gui/<uid>` from a LaunchAgent, so it starts at login.
- `KeepAlive` is on. If the shortcut is already taken,
  `RegisterEventHotKey` fails and the log at `~/Library/Logs/MacShot.log` shows it;
  launchd retries every `ThrottleInterval` seconds.
- The listener executes the command directly (no shell). The shim uses
  `MACSHOT_PYTHON` because launchd's `PATH` does not include Homebrew or
  python.org installs.
- Rapid presses cannot open two selection UIs: see the grab lock above.
- Alerts use `osascript` and `afplay` with argv lists. The notification text is
  passed to `on run argv`, never inserted into the script.
- Changing the key means editing `hotKeyModifiers` / `hotKeyKeyCode` in the
  Swift file and rerunning `bin/install-hotkey`.

## Commands

```sh
# Run the window
./bin/macshot
python3 -m macshot

# Install/remove the global hotkey (Control+Shift+4)
./bin/install-hotkey           # silent clipboard grab (default)
./bin/install-hotkey --gui     # open the MacShot window instead
./bin/uninstall-hotkey

# Install as a command
python3 -m pip install .
macshot
```

## Code conventions

- Python 3.11+, `from __future__ import annotations`, type hints.
- Keep `capture.py` side-effect free until a capture call.
- GUI work runs in a worker thread; marshal back to the UI with
  `root.after(0, ...)`.
- Errors: `CaptureCancelled` (Esc), `CaptureBusy` (a grab is already running),
  `CaptureError` (capture failure, optional `hint`), `TextGrabError` (OCR/clipboard failure, optional `hint`).
- Keep user-facing text short and actionable. Mention the exact System
  Settings path when permissions are involved.

## Verifying changes (only when the user asks)

There is no test suite. To check by hand:

1. `./bin/macshot`, drag over visible text, then `pbpaste` → the text is there.
2. Launch again, press Space, click a window → its text is copied.
3. Launch again, press Esc → the window returns and reports "Cancelled."

Do not run captures as part of automated checks unless asked.

## Do not

- Do not add a CLI with extra modes or options.
- Do not add Pillow, mss, ffmpeg, PyObjC, or a custom CoreGraphics pipeline.
- Do not add a preview pane, editor, annotation tools, or upload features.
- Do not add tests while the user has asked for none.
- Do not commit `__pycache__/`, `.venv/`, or screenshots.
