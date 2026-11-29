# MacShot

A tiny macOS text grabber. Select part of the screen, and its text goes
straight to your clipboard.

- the native selection crosshair appears (same UI as **⌘⇧4**)
- drag to select a region
- press **Space** to switch to window selection
- press **Esc** to cancel
- text is read with Apple's Vision framework and copied with `pbcopy`

No image is saved, no window appears when using the hotkey, and there are no
third-party runtime dependencies or network calls.

## Requirements

- macOS 13 or later (for automatic OCR language detection)
- Python 3.11+
- Tkinter only if you use the optional window mode

## Install the hotkey

```sh
./bin/install-hotkey
```

This compiles two native helpers with the system Swift compiler and installs a
LaunchAgent:

```
~/Library/LaunchAgents/com.macshot.hotkey.plist
~/Library/Application Support/MacShot/bin/MacShotHotkey
~/Library/Application Support/MacShot/bin/MacShotOCR
```

Then press **Control + Shift + 4** anywhere:

1. select an area (or a window with Space)
2. the shutter sound plays, the selection disappears, nothing else pops up
3. the recognized text is on the clipboard — paste it with **⌘V**

If the selection contains no text, the clipboard is left untouched. Cancel with
**Esc** and nothing is copied.

To use the small window instead of the silent hotkey action:

```sh
./bin/install-hotkey --gui
```

To remove the shortcut:

```sh
./bin/uninstall-hotkey
```

The listener uses Carbon's `RegisterEventHotKey`, so it does **not** need
Accessibility permission. Logs go to `/tmp/macshot-hotkey.log`.

## Run the window directly

```sh
./bin/macshot
# or
python3 -m macshot
```

On launch, the window hides and starts the selection immediately. When it
returns, it reports how many characters were copied. Click **Copy text from
screen** to grab again. Set `AUTO_START = False` in `macshot/gui.py` if you want
to click the button first.

You can also install it as a command:

```sh
python3 -m pip install .
macshot
```

## How it works

```
Control+Shift+4
      │
      ▼
tools/MacShotHotkey.swift       Carbon global hotkey listener
      │
      ▼
bin/macshot-copy-text           silent launcher
      │
      ▼
macshot/textgrab.py
      ├── screencapture -i <temp png>   native selection
      ├── tools/MacShotOCR.swift        Vision text recognition
      └── pbcopy                        clipboard
```

The image is written to `~/Library/Application Support/MacShot/cache/` and
deleted immediately after recognition (`screencapture` can refuse system temp
paths). Capture follows the native defaults: shutter sound on (`-x` is not
passed), no cursor (`-C` is not passed), and window shadows kept (`-o` is not
passed).

## Permissions

If macOS blocks screen capture, enable **System Settings → Privacy & Security →
Screen Recording** for the app that launches MacShot (usually Terminal or
iTerm). The window mode detects the common permission error and offers to open
the settings pane.

## Troubleshooting

If the hotkey does nothing:

1. Remove any matching assignment in **System Settings → Keyboard → Keyboard
   Shortcuts** or the **Shortcuts** app; two bindings can conflict.
2. Watch the log while pressing the key:

   ```sh
   tail -f /tmp/macshot-hotkey.log
   ```

   A working press appends `MacShotHotkey: hotkey pressed`, followed by
   `MacShot: copied N characters` after a successful grab.

3. Reinstall with `./bin/install-hotkey` if nothing appears.

To change the keys, edit `hotKeyModifiers` and `hotKeyKeyCode` in
`tools/MacShotHotkey.swift`, then rerun `./bin/install-hotkey`.

## Project layout

```
macshot/
├── __main__.py     # python -m macshot
├── capture.py      # native screencapture, cancel/error mapping
├── textgrab.py     # capture → Vision OCR → clipboard
├── textcopy.py     # silent entry point for the hotkey
└── gui.py          # optional Tkinter window
tools/
├── MacShotHotkey.swift   # Carbon global hotkey listener
└── MacShotOCR.swift      # Vision text recognition
bin/
├── macshot               # run the window
├── macshot-copy-text     # silent hotkey action
├── install-hotkey        # compile + install the LaunchAgent
└── uninstall-hotkey      # remove it
```

## Tests

Per request, there is no automated test suite.

## License

MIT. See `LICENSE`.
