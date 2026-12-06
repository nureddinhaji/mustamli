# mustamli

[العربية](https://github.com/nureddinhaji/mustamli/blob/main/README.ar.md)

Offline Arabic voice dictation (speech-to-text, voice typing) for the Linux desktop. Press a shortcut, speak, press it again: what you said is typed where your cursor is, in any application.

*Mustamli* (مُستملي) is the classical name for the student who asks a teacher to dictate and writes down what is dictated.

Speech recognition runs on your own computer with [TinyASR](https://github.com/dkaraush/tinyasr). After the first setup it needs no internet connection, and no audio leaves the machine.

## Requirements

- Linux on x86-64 with glibc 2.28 or newer, in an **X11** session (Wayland is not supported yet).
- Python 3.12 or newer.
- libnotify 0.7.10 or newer, which Debian 12, Ubuntu 24.04, Linux Mint 22 and later have. Older releases such as Ubuntu 22.04 and Linux Mint 21 are not supported.
- The commands `arecord`, `xclip`, `xdotool` and `notify-send`. On Debian, Ubuntu or Linux Mint:

  ```sh
  sudo apt install alsa-utils xclip xdotool libnotify-bin
  ```

## Install

```sh
uv tool install mustamli
mustamli setup
```

`setup` checks the commands above, downloads the Arabic model once (about 33 MB) and, on Cinnamon, adds the shortcut **Ctrl+Alt+Space**. To pick another shortcut:

```sh
mustamli setup --shortcut '<Control><Alt>d'
```

On other desktops, `setup` prints the command to bind; add it as a custom shortcut in your desktop's keyboard settings.

Install with `uv tool install` (or `pipx install`), not `uvx`: the shortcut points at the installed Python, and `uvx` keeps it in a cache that may be cleared.

## Use

1. Press the shortcut and speak. A notification shows that it is recording.
2. Press the shortcut again. The text is pasted at the cursor and shown in a notification.

In common terminals (GNOME Terminal, Konsole and others) the text is pasted with Ctrl+Shift+V; everywhere else with Ctrl+V. The text also stays in the clipboard, so you can paste it again.

Recording stops by itself after 5 minutes, and what was recorded is transcribed.

| Command | What it does |
|---|---|
| `mustamli toggle` | Start recording, or stop and paste (this is what the shortcut runs) |
| `mustamli cancel` | Stop recording without pasting anything |
| `mustamli status` | Print `recording`, `idle` or `not running` |
| `mustamli stop` | Stop the background process |

The first press starts a small background process that keeps the model loaded, so later presses respond at once. After `uv tool upgrade mustamli`, run `mustamli stop` so the next press starts the new version.

## Privacy

- Audio is recorded to a temporary file in `$XDG_RUNTIME_DIR/mustamli`, which lives in memory on most systems, and the file is deleted as soon as it is transcribed or cancelled.
- The text is shown in a desktop notification and left in the clipboard. Your desktop may keep notifications in its history.
- The text is never written to the log (`~/.local/state/mustamli/daemon.log`), which holds only start-up messages and errors.

## Limits

- Arabic only. Dialects are transcribed as spoken; English words in an Arabic sentence are usually left out.
- X11 only.
- One recording is at most 5 minutes long.

## Uninstall

1. Run `mustamli stop`.
2. On Cinnamon, remove the shortcut in System Settings → Keyboard → Shortcuts → Custom Shortcuts.
3. Run `uv tool uninstall mustamli`.

The model stays in `~/.cache/tinyasr`, which other programs using TinyASR share. Delete that folder if nothing else needs it.

## Credits

- [TinyASR](https://github.com/dkaraush/tinyasr) by dkaraush: the speech recognition engine and models. The models were trained mainly on [ESPnet YODAS v3](https://huggingface.co/datasets/espnet/yodas3).
- [tinyasr-python](https://github.com/yshalsager/tinyasr-python) by yshalsager: the Python package mustamli is built on.
- [Silero VAD](https://github.com/snakers4/silero-vad): voice activity detection, used inside TinyASR.

## License

[GPL-3.0-or-later](https://github.com/nureddinhaji/mustamli/blob/main/LICENSE).
