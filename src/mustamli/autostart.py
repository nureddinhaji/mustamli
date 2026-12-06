import configparser
import re
import shutil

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


def read_entry():
    path = desktop_file()
    if not path.exists():
        return None
    entry = configparser.ConfigParser(interpolation=None, strict=False)
    # Read like Cinnamon reads it through GLib: keys are case-sensitive, and only true or 1 counts as true.
    entry.optionxform = str
    try:
        entry.read(path, encoding='utf-8')
    except (configparser.Error, UnicodeDecodeError):
        # A hand-edited file that cannot be parsed may still start, so it is read as having no keys.
        return {}
    return dict(entry['Desktop Entry']) if entry.has_section('Desktop Entry') else {}


def is_enabled():
    section = read_entry()
    if section is None:
        return False
    # Startup Applications switches an entry off by rewriting it; Cinnamon starts it only if this key is absent, true or 1.
    switched_off = section.get('X-GNOME-Autostart-enabled', 'true') not in ('true', '1')
    hidden = section.get('Hidden') in ('true', '1')
    return not (switched_off or hidden)


def missing_program():
    # Cinnamon skips an entry whose TryExec is gone, as after reinstalling mustamli with another tool.
    program = (read_entry() or {}).get('TryExec')
    return program if program and shutil.which(program) is None else None
