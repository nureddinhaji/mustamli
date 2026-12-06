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


# xdotool 3.20160805 (Debian, Ubuntu 24.04, Mint 22) has no getwindowclassname; search --class exists everywhere.
TERMINAL_PATTERN = '^(' + '|'.join(sorted(TERMINAL_CLASSES)) + ')$'


def active_window_is_terminal():
    active = subprocess.run(['xdotool', 'getactivewindow'], check=False, capture_output=True, text=True).stdout.strip()
    terminals = subprocess.run(
        ['xdotool', 'search', '--class', TERMINAL_PATTERN], check=False, capture_output=True, text=True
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
    )


def deliver(text, settings):
    if settings.mode == 'clipboard':
        copy(text)
        return
    copy(text)
    # The shortcut's own keys may still be held when the paste fires.
    time.sleep(0.15)
    keys = 'ctrl+shift+v' if active_window_is_terminal() else 'ctrl+v'
    subprocess.run(['xdotool', 'key', '--clearmodifiers', keys], check=True)
