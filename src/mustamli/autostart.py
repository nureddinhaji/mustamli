import configparser
import re

from platformdirs import user_config_path

# Exec in a desktop entry has two layers of escaping; a path that needs neither is refused rather than risked.
UNSAFE = re.compile(r'[\s"\'\\$`%;&|<>*?#()~=]')


def desktop_file():
    return user_config_path() / 'autostart' / 'mustamli.desktop'


def enable(python):
    if UNSAFE.search(python):
        raise ValueError(f'cannot start at login from a python path with spaces or symbols: {python}')
    path = desktop_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Rewritten every time, so "on" also undoes a switch-off made in Startup Applications.
    path.write_text(
        '[Desktop Entry]\n'
        'Type=Application\n'
        'Name=Mustamli\n'
        'Name[ar]=مُستملي\n'
        'Comment=Keep the Arabic dictation model loaded for instant dictation\n'
        f'TryExec={python}\n'
        # -P: the session starts it in the home folder, where a stray mustamli.py would otherwise be imported.
        f'Exec={python} -P -m mustamli start\n'
        'X-GNOME-Autostart-enabled=true\n',
        encoding='utf-8',
    )


def disable():
    desktop_file().unlink(missing_ok=True)


def is_enabled():
    path = desktop_file()
    if not path.exists():
        return False
    # Startup Applications switches an entry off by rewriting the file, not by deleting it.
    entry = configparser.ConfigParser(interpolation=None, strict=False)
    # Read like Cinnamon reads it through GLib: keys are case-sensitive, and only true or 1 counts as true.
    entry.optionxform = str
    try:
        entry.read(path, encoding='utf-8')
    except (configparser.Error, UnicodeDecodeError):
        # A hand-edited file that cannot be parsed may still start, so it is not reported as off.
        return True
    section = entry['Desktop Entry'] if entry.has_section('Desktop Entry') else {}
    # Cinnamon starts the entry only if this key is absent or true; Hidden is ignored unless it is true.
    switched_off = section.get('X-GNOME-Autostart-enabled', 'true') not in ('true', '1')
    hidden = section.get('Hidden') in ('true', '1')
    return not (switched_off or hidden)
