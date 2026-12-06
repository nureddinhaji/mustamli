# mustamli

[العربية](https://github.com/nureddinhaji/mustamli/blob/main/README.ar.md)

Offline Arabic voice dictation (speech-to-text, voice typing) for the Linux desktop. Press a shortcut, speak, press it again: what you said is typed where your cursor is, in any application.

*Mustamli* (مُستملي) is the classical name for the student who asks a teacher to dictate and writes down what is dictated.

Speech recognition runs on your own computer with [TinyASR](https://github.com/dkaraush/tinyasr). After the first setup it needs no internet connection, and no audio leaves the machine.

## Requirements

- Linux on x86-64 with glibc 2.28 or newer, in an **X11** session (Wayland is not supported yet).
- Python 3.12 or newer. `uv tool install` downloads it by itself when the system has an older one, as Ubuntu 22.04 and Linux Mint 21 do; with `pipx`, install Python 3.12 first, or use a pipx new enough to fetch one.
- The commands `arecord`, `xclip` and `xdotool`. On Debian, Ubuntu or Linux Mint:

  ```sh
  sudo apt install alsa-utils xclip xdotool
  ```

- For notifications, `notify-send` from libnotify 0.7.10 or newer (package `libnotify-bin`; Debian 12, Ubuntu 24.04, Linux Mint 22 and later), or else `gdbus` (package `libglib2.0-bin`, usually already installed), which mustamli uses on older releases such as Ubuntu 22.04 and Linux Mint 21.
- Only to choose a microphone other than the system default: `pactl` 15.99.1 or newer (package `pulseaudio-utils`) and the ALSA `pulse` device (package `libasound2-plugins`). Both are usually already installed.

## Install

```sh
uv tool install mustamli
mustamli setup
```

`setup` checks the required commands and notifications above, downloads the Arabic model once (about 33 MB) and, on Cinnamon, adds the shortcut **Ctrl+Alt+Space**. To pick another shortcut:

```sh
mustamli setup --shortcut '<Control><Alt>d'
```

To change it later, on Cinnamon:

```sh
mustamli shortcut '<Control><Alt>d'
```

On other desktops, `setup` prints the command to bind; add it as a custom shortcut in your desktop's keyboard settings.

To load the model at login, so even the first press responds at once:

```sh
mustamli autostart on
```

Install with `uv tool install` (or `pipx install`), not `uvx`: the shortcut points at the installed Python, and `uvx` keeps it in a cache that may be cleared.

## Use

1. Press the shortcut and speak. A notification shows that it is recording.
2. Press the shortcut again. The text is pasted at the cursor and shown in a notification.

In common terminals (GNOME Terminal, Konsole and others) the text is pasted with Ctrl+Shift+V; everywhere else with Ctrl+V. The text also stays in the clipboard, so you can paste it again (unless `restore_clipboard` is on, see Settings).

Recording stops by itself after 5 minutes, and what was recorded is transcribed. The limit can be changed in the settings.

| Command | What it does |
|---|---|
| `mustamli toggle` | Start recording, or stop and paste (this is what the shortcut runs) |
| `mustamli cancel` | Stop recording without pasting anything |
| `mustamli last` | Paste the last dictated text again (copy it, in clipboard mode) |
| `mustamli status` | Print `recording`, `idle` or `not running` |
| `mustamli start` | Start the background process now, so the first press needs no wait |
| `mustamli stop` | Stop the background process |
| `mustamli autostart [on\|off]` | Show whether the background process starts at login, or turn it on or off |
| `mustamli config` | Create the settings file if needed, print its path and check it |
| `mustamli devices` | List the microphones that can be set in the settings |
| `mustamli shortcut [ACCEL]` | Show the shortcut, or change it (Cinnamon) |
| `mustamli doctor` | Check everything mustamli needs, without recording, and say how to fix each problem |
| `mustamli uninstall` | Remove the shortcut and autostart and stop the background process, before uninstalling |
| `mustamli --version` | Print the version |

The first press starts a small background process that keeps the model loaded, so later presses respond at once. After `uv tool upgrade mustamli`, run `mustamli stop` so the next press starts the new version.

`mustamli last` pastes into the window that is active when it runs. To paste into another application, bind it to a shortcut of its own; typed in a terminal, it pastes into that terminal.

If something does not work, run `mustamli doctor` first.

## Settings

Run `mustamli config`. It creates `~/.config/mustamli/config.toml` with every setting written out and turned off by a `#`, prints the file's path and checks it. To change a setting, remove the `# ` at the start of its line. Changes apply from the next recording; nothing needs restarting. Run `mustamli config` again after editing to check the file: while the file has a mistake, a press shows an error instead of recording, until it is fixed.

| Section | Setting | Default | What it does |
|---|---|---|---|
| `[recording]` | `max_seconds` | `300` | Stop by itself after this many seconds, from 10 to 1200 |
| | `microphone` | `""` | A name from `mustamli devices`; empty means the system default |
| | `sounds` | `false` | A short tone when recording starts and stops |
| `[output]` | `mode` | `"paste"` | `"paste"` at the cursor, or `"clipboard"` to only copy the text |
| | `restore_clipboard` | `false` | After pasting, put back the text the clipboard held before |
| `[text]` | `arabic_digits` | `false` | Write 1452 as ١٤٥٢ and 3.5 as ٣٫٥ |
| `[text.replacements]` | | none | Replace a spoken phrase with other text |

For example:

```toml
[recording]
sounds = true

[text]
arabic_digits = true

[text.replacements]
"سطر جديد" = "\n"
"مستملي" = "مُستملي"
```

- **Replacements** run in the order written, and only whole words match. `"\n"` starts a new line, `""` deletes the phrase, and a replacement that starts with a closing mark, such as `،` `.` `؟` `)` or `»`, joins the word before it. Write the phrase exactly as mustamli writes it: `أ`, `ا` and `إ` are different letters, and so are `ة` and `ه`.
- **Arabic digits** apply to the phrases as well as to the text, so a phrase such as `"الآية 5"` still matches with `arabic_digits` on. Words with Latin letters, such as `mp3` or `COVID-19`, keep their digits.
- **Restoring the clipboard** is off by default because it is a race: mustamli waits half a second after pasting, then puts the old text back if the clipboard still holds the dictation. An application that reads the clipboard later than that pastes the old text instead. Only plain text is put back; formatted text, an image or copied files are left as the dictation.

## Privacy

- Audio is recorded to a temporary file in `$XDG_RUNTIME_DIR/mustamli`, which lives in memory on most systems, and the file is deleted as soon as it is transcribed or cancelled.
- The text is shown in a desktop notification and left in the clipboard, unless `restore_clipboard` puts the old text back. Your desktop may keep notifications in its history.
- The last text is kept in the background process's memory for `mustamli last`, and is gone when the process stops.
- mustamli never writes the text to disk or to the log (`~/.local/state/mustamli/daemon.log`), which holds only start-up messages and errors.

## Limits

- Arabic only. Dialects are transcribed as spoken; English words in an Arabic sentence are usually left out.
- X11 only.
- One recording is at most 20 minutes long (5 by default).

## Uninstall

1. Run `mustamli uninstall`. It removes the shortcut on Cinnamon (on other desktops, remove it yourself in the keyboard settings), turns autostart off and stops the background process.
2. Run the command it prints at the end, such as `uv tool uninstall mustamli`.

It also lists what it keeps: the settings file, the log folder and the model in `~/.cache/tinyasr`. Delete them if you no longer need them; other programs using TinyASR share the model.

## Credits

- [TinyASR](https://github.com/dkaraush/tinyasr) by dkaraush: the speech recognition engine and models. The models were trained mainly on [ESPnet YODAS v3](https://huggingface.co/datasets/espnet/yodas3).
- [tinyasr-python](https://github.com/yshalsager/tinyasr-python) by yshalsager: the Python package mustamli is built on.
- [Silero VAD](https://github.com/snakers4/silero-vad): voice activity detection, used inside TinyASR.

## License

[GPL-3.0-or-later](https://github.com/nureddinhaji/mustamli/blob/main/LICENSE).
