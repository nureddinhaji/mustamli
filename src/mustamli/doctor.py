import os
import platform
import shlex
import shutil
import subprocess
from importlib.metadata import version

from tinyasr import Model

from . import autostart, config
from .cli import send
from .notify import detect_backend
from .recorder import Recorder
from .setup import TOOLS, current_entry, is_cinnamon, toggle_command

OK, FAIL, INFO = '✓', '✗', '·'


def check_session():
    session = os.environ.get('XDG_SESSION_TYPE', '') or 'unknown'
    if session == 'x11':
        return OK, 'session', 'X11', None
    return FAIL, 'session', session, 'log in to an X11 session; Wayland is not supported yet'


def check_commands():
    missing = [tool for tool in TOOLS if shutil.which(tool) is None]
    if not missing:
        return OK, 'commands', ', '.join(TOOLS), None
    packages = ' '.join(TOOLS[tool] for tool in missing)
    return FAIL, 'commands', f'missing {", ".join(missing)}', f'sudo apt install {packages}'


def check_notifications():
    backend = detect_backend()
    if backend is None:
        detail = 'neither notify-send 0.7.10 or newer nor gdbus was found'
        return FAIL, 'notifications', detail, 'sudo apt install libglib2.0-bin'
    return OK, 'notifications', backend, None


def check_model():
    try:
        Model('ar', offline=True)
    except OSError as error:
        return FAIL, 'model', str(error), 'mustamli setup'
    return OK, 'model', 'Arabic model ready', None


def check_settings():
    path = config.config_path()
    try:
        settings = config.load(path)
    except (config.ConfigError, OSError) as error:
        return (FAIL, 'settings', str(error), f'edit {path}, then run: mustamli config'), None
    detail = str(path) if path.exists() else 'defaults (no settings file)'
    return (OK, 'settings', detail, None), settings


def check_microphone(saved):
    if not saved:
        return INFO, 'microphone', 'system default', None
    try:
        current = Recorder.resolve_microphone(saved)
    except RuntimeError as error:
        # The message already says what to do: run mustamli devices, or install pactl.
        return FAIL, 'microphone', str(error), None
    return OK, 'microphone', current if current == saved else f'{current} (saved as {saved})', None


def check_shortcut():
    if not is_cinnamon():
        return INFO, 'shortcut', f'add a keyboard shortcut in your desktop settings that runs: {toggle_command()}', None
    try:
        entry = current_entry()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        return FAIL, 'shortcut', f'could not read it: {error}', 'check that gsettings works (package libglib2.0-bin)'
    if entry is None or not entry['binding']:
        return (
            FAIL,
            'shortcut',
            'not set' if entry is None else 'no key set',
            "mustamli shortcut '<Control><Alt>space'",
        )
    # After reinstalling with another tool the key would still run the old, removed python.
    program = shlex.split(entry['command'])[0]
    if shutil.which(program) is None:
        return FAIL, 'shortcut', f'it runs {program}, which no longer exists', 'mustamli setup'
    return OK, 'shortcut', ', '.join(entry['binding']), None


def check_daemon():
    try:
        reply = send('status')
    except (OSError, SystemExit) as error:
        return INFO, 'daemon', f'not reachable: {error}', None
    return INFO, 'daemon', f'running, {reply}' if reply else 'not running (starts at the first press)', None


def check_autostart():
    if not autostart.is_enabled():
        return INFO, 'autostart', 'off', None
    missing = autostart.missing_program()
    if missing:
        return FAIL, 'autostart', f'on, but it runs {missing}, which no longer exists', 'mustamli autostart on'
    return INFO, 'autostart', 'on', None


def check_versions():
    detail = f'mustamli {version("mustamli")}, tinyasr {version("tinyasr")}, Python {platform.python_version()}'
    return INFO, 'versions', detail, None


def run_checks():
    results = [check_session(), check_commands(), check_notifications(), check_model()]
    settings_result, settings = check_settings()
    results.append(settings_result)
    if settings is not None:
        results.append(check_microphone(settings.microphone))
    results += [check_shortcut(), check_daemon(), check_autostart(), check_versions()]
    return results


def main():
    results = run_checks()
    for mark, name, detail, fix in results:
        print(f'{mark} {name}: {detail}')
        if fix:
            print(f'  fix: {fix}')
    problems = sum(mark == FAIL for mark, *_ in results)
    print('All checks passed.' if not problems else f'{problems} problem{"s" * (problems > 1)} found.')
    return 1 if problems else 0
