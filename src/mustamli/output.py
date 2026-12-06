import subprocess
import time

TERMINAL_CLASSES = {
    'gnome-terminal',
    'kitty',
    'alacritty',
    'konsole',
    'tilix',
    'terminator',
    'xfce4-terminal',
    'mate-terminal',
    'org.wezfurlong.wezterm',
}
RESTORE_DELAY = 0.5
# A stuck X client must not freeze the daemon; the timeout turns into an error notification.
COMMAND_TIMEOUT = 5
# What GTK and Qt offer for plain text; any other target means richer content.
PLAIN_TEXT_TARGETS = {
    'TARGETS',
    'TIMESTAMP',
    'MULTIPLE',
    'SAVE_TARGETS',
    'UTF8_STRING',
    'STRING',
    'TEXT',
    'COMPOUND_TEXT',
    'text/plain',
    'text/plain;charset=utf-8',
}


# xdotool 3.20160805 (Debian, Ubuntu 24.04, Mint 22) has no getwindowclassname; search --class exists everywhere.
TERMINAL_PATTERN = '^(' + '|'.join(sorted(TERMINAL_CLASSES)) + ')$'


def active_window_is_terminal():
    active = subprocess.run(
        ['xdotool', 'getactivewindow'], check=False, capture_output=True, text=True, timeout=COMMAND_TIMEOUT
    ).stdout.strip()
    terminals = subprocess.run(
        ['xdotool', 'search', '--class', TERMINAL_PATTERN],
        check=False,
        capture_output=True,
        text=True,
        timeout=COMMAND_TIMEOUT,
    ).stdout.split()
    return bool(active) and active in terminals


def copy(text):
    # xclip forks a child that serves the clipboard; captured pipes would block run() until it exits.
    subprocess.run(
        ['xclip', '-selection', 'clipboard'],
        input=text.encode(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=COMMAND_TIMEOUT,
    )


def read_clipboard():
    # xclip serves one target, so a copied file or formatted text would come back as bare text; only plain text is kept.
    try:
        targets = subprocess.run(
            ['xclip', '-selection', 'clipboard', '-o', '-t', 'TARGETS'], capture_output=True, timeout=2, check=False
        )
        offered = set(targets.stdout.decode(errors='replace').split())
        if 'UTF8_STRING' not in offered or not offered <= PLAIN_TEXT_TARGETS:
            return None
        content = subprocess.run(
            ['xclip', '-selection', 'clipboard', '-o', '-t', 'UTF8_STRING'], capture_output=True, timeout=2, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return None if content.returncode else content.stdout.decode(errors='replace')


def deliver(text, settings):
    if settings.mode == 'clipboard':
        copy(text)
        return
    previous = read_clipboard() if settings.restore_clipboard else None
    copy(text)
    # The shortcut's own keys may still be held when the paste fires.
    time.sleep(0.15)
    keys = 'ctrl+shift+v' if active_window_is_terminal() else 'ctrl+v'
    subprocess.run(['xdotool', 'key', '--clearmodifiers', keys], check=True, timeout=COMMAND_TIMEOUT)
    if previous is not None:
        # Give the app time to read our text, then restore only if nothing new was copied meanwhile.
        time.sleep(RESTORE_DELAY)
        if read_clipboard() == text:
            copy(previous)
