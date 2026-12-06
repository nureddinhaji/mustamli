import os
import re
import shlex
import shutil
import subprocess
import sys

from tinyasr import Model

from .gvariant import list_literal, literal, parse
from .notify import detect_backend

# Notifications are checked apart: either notify-send or gdbus will do.
TOOLS = {'arecord': 'alsa-utils', 'xclip': 'xclip', 'xdotool': 'xdotool'}
NAME = 'مُستملي'
DEFAULT_SHORTCUT = '<Control><Alt>space'
EXAMPLE = "mustamli setup --shortcut '<Control><Alt>d'"
# Cinnamon skips a modifier it does not know, so a typo such as <Contrl> would bind a different, shorter key.
MODIFIER = r'(?i:primary|control|ctrl|ctl|shift|shft|alt|meta|super|hyper|mod[1-5])'
SHORTCUT_PATTERN = re.compile(rf'(<{MODIFIER}>)+[A-Za-z0-9_]+')
KEYBINDINGS = 'org.cinnamon.desktop.keybindings'
CUSTOM_SCHEMA = f'{KEYBINDINGS}.custom-keybinding:/org/cinnamon/desktop/keybindings/custom-keybindings/{{}}/'
# Cinnamon's own settings app toggles this entry in custom-list to force a reload; it is not a shortcut.
DUMMY_ENTRY = '__dummy__'
MODIFIER_ALIASES = {
    'primary': 'control',
    'ctrl': 'control',
    'ctl': 'control',
    'shft': 'shift',
    'mod1': 'alt',
    'mod4': 'super',
}


GSETTINGS_TIMEOUT = 5


class GsettingsError(Exception):
    pass


def gsettings(*args):
    try:
        result = subprocess.run(
            ['gsettings', *args], capture_output=True, text=True, check=False, timeout=GSETTINGS_TIMEOUT
        )
    except subprocess.TimeoutExpired:
        raise GsettingsError('gsettings did not answer; is the desktop session running?') from None
    if result.returncode:
        # CalledProcessError would hide gsettings' own message, such as a missing schema.
        raise GsettingsError(f'gsettings failed: {result.stderr.strip() or f"exit code {result.returncode}"}')
    return result.stdout.strip()


def normalize(accelerator):
    modifiers = re.findall(r'<(\w+)>', accelerator)
    key = re.sub(r'<\w+>', '', accelerator)
    return frozenset(MODIFIER_ALIASES.get(name.lower(), name.lower()) for name in modifiers), key.lower()


def free_slot(custom_list):
    number = 0
    while f'custom{number}' in custom_list:
        number += 1
    return f'custom{number}'


def find_conflict(shortcut, bindings):
    target = normalize(shortcut)
    for owner, accelerators in bindings:
        if any(accelerator and normalize(accelerator) == target for accelerator in accelerators):
            return owner
    return None


def custom_entries(custom_list, run):
    entries = {}
    for slot in custom_list:
        if slot != DUMMY_ENTRY:
            schema = CUSTOM_SCHEMA.format(slot)
            entries[slot] = {key: parse(run('get', schema, key)) for key in ('name', 'command', 'binding')}
    return entries


def system_bindings(run):
    for schema in (KEYBINDINGS, f'{KEYBINDINGS}.wm', f'{KEYBINDINGS}.media-keys'):
        for line in run('list-recursively', schema).splitlines():
            schema_name, key, value = line.split(' ', 2)
            if key != 'custom-list':
                yield f'{schema_name} {key}', parse(value)


def is_ours(command):
    # A shortcut added by an older install or by hand points at another python, or at the mustamli script itself.
    try:
        words = shlex.split(command)
    except ValueError:
        return False
    return words[-3:] == ['-m', 'mustamli', 'toggle'] or (
        len(words) == 2 and os.path.basename(words[0]) == 'mustamli' and words[1] == 'toggle'
    )


def our_slot(entries):
    return next((slot for slot, entry in entries.items() if is_ours(entry['command'])), None)


def touch_custom_list(custom_list, run):
    # Cinnamon re-reads a slot's command and binding only when custom-list changes; its settings app does the same.
    if DUMMY_ENTRY in custom_list:
        touched = [slot for slot in custom_list if slot != DUMMY_ENTRY]
    else:
        touched = [*custom_list, DUMMY_ENTRY]
    run('set', KEYBINDINGS, 'custom-list', list_literal(touched))


def refuse_conflict(shortcut, entries, run):
    # Our own entries never conflict: setting our key again only refreshes it, and a second copy runs the same command.
    custom = [
        (entry['name'] or slot, entry['binding']) for slot, entry in entries.items() if not is_ours(entry['command'])
    ]
    owner = find_conflict(shortcut, [*custom, *system_bindings(run)])
    if owner:
        print(
            f'mustamli: {shortcut} is already used by {owner}. Choose another shortcut, for example:', file=sys.stderr
        )
        print("  mustamli shortcut '<Control><Alt>d'", file=sys.stderr)
    return owner is not None


def current_entry(run=gsettings):
    entries = custom_entries(parse(run('get', KEYBINDINGS, 'custom-list')), run)
    slot = our_slot(entries)
    return None if slot is None else entries[slot]


def current_binding(run=gsettings):
    entry = current_entry(run)
    return None if entry is None else entry['binding']


def add_slot(command, shortcut, custom_list, entries, run):
    if refuse_conflict(shortcut, entries, run):
        return 1
    slot = free_slot(custom_list)
    schema = CUSTOM_SCHEMA.format(slot)
    # The slot is filled before it is listed, so Cinnamon never loads a listed shortcut without a command.
    run('set', schema, 'name', literal(NAME))
    run('set', schema, 'command', literal(command))
    run('set', schema, 'binding', list_literal([shortcut]))
    run('set', KEYBINDINGS, 'custom-list', list_literal([*custom_list, slot]))
    print(f'Shortcut added: press {shortcut} to start dictation, and again to stop and paste.')
    return 0


def update_slot(command, shortcut, slot, custom_list, entries, run):
    if shortcut and refuse_conflict(shortcut, entries, run):
        return 1
    schema = CUSTOM_SCHEMA.format(slot)
    if shortcut and entries[slot]['binding'] != [shortcut]:
        run('set', schema, 'binding', list_literal([shortcut]))
    command_changed = command is not None and entries[slot]['command'] != command
    if command_changed:
        run('set', schema, 'command', literal(command))
        print(f'The shortcut now runs: {command}')
    # Also when nothing changed, so asking for the same key again repairs a reload that failed earlier.
    if shortcut or command_changed:
        touch_custom_list(custom_list, run)
    binding = [shortcut] if shortcut else entries[slot]['binding']
    print(f'Shortcut: {", ".join(binding) or "no key set"}')
    return 0


def register_cinnamon(command, shortcut, run=gsettings):
    # command None keeps whatever python the existing entry runs.
    custom_list = parse(run('get', KEYBINDINGS, 'custom-list'))
    entries = custom_entries(custom_list, run)
    slot = our_slot(entries)
    if slot is None:
        return add_slot(command or toggle_command(), shortcut or DEFAULT_SHORTCUT, custom_list, entries, run)
    return update_slot(command, shortcut, slot, custom_list, entries, run)


def remove_cinnamon(run=gsettings):
    custom_list = parse(run('get', KEYBINDINGS, 'custom-list'))
    ours = [slot for slot, entry in custom_entries(custom_list, run).items() if is_ours(entry['command'])]
    if not ours:
        return False
    # Unlisting first is the change Cinnamon reacts to, so the key stops before the slot is cleared.
    run('set', KEYBINDINGS, 'custom-list', list_literal([slot for slot in custom_list if slot not in ours]))
    for slot in ours:
        for key in ('name', 'command', 'binding'):
            run('reset', CUSTOM_SCHEMA.format(slot), key)
    return True


def toggle_command():
    # -P: shortcuts run in the home folder, where a stray mustamli.py would otherwise be imported instead.
    return shlex.join([sys.executable, '-P', '-m', 'mustamli', 'toggle'])


def is_cinnamon():
    return 'Cinnamon' in os.environ.get('XDG_CURRENT_DESKTOP', '')


def shortcut(accelerator=None, run=gsettings):
    if not is_cinnamon():
        print_manual_shortcut(toggle_command())
        return 1
    try:
        if accelerator is None:
            binding = current_binding(run)
            print('not set' if binding is None else ', '.join(binding) or 'no key set')
            return 0
        if not SHORTCUT_PATTERN.fullmatch(accelerator):
            print(f'mustamli: invalid shortcut {accelerator!r}. Example: <Control><Alt>d', file=sys.stderr)
            return 1
        return register_cinnamon(None, accelerator, run)
    except (OSError, ValueError, GsettingsError) as error:
        print(f'mustamli: could not change the shortcut: {error}', file=sys.stderr)
        return 1


def print_manual_shortcut(command):
    print('Add a custom keyboard shortcut in your desktop settings that runs:')
    print(f'  {command}')


def main(shortcut=None):
    session = os.environ.get('XDG_SESSION_TYPE', '')
    if session != 'x11':
        print(f'mustamli: only X11 sessions are supported; this session is "{session or "unknown"}".', file=sys.stderr)
        return 1
    if shortcut is not None and not SHORTCUT_PATTERN.fullmatch(shortcut):
        print(f'mustamli: invalid shortcut {shortcut!r}. Example:', file=sys.stderr)
        print(f'  {EXAMPLE}', file=sys.stderr)
        return 1
    missing = [tool for tool in TOOLS if shutil.which(tool) is None]
    if missing:
        print(f'mustamli: missing commands: {", ".join(missing)}', file=sys.stderr)
        print(f'On Debian, Ubuntu or Linux Mint: sudo apt install {" ".join(TOOLS[tool] for tool in missing)}')
        print('On other distributions, install the packages that provide these commands.')
        return 1
    if detect_backend() is None:
        print('mustamli: notifications need notify-send from libnotify 0.7.10 or newer, or gdbus.', file=sys.stderr)
        print('On Debian, Ubuntu or Linux Mint: sudo apt install libnotify-bin libglib2.0-bin', file=sys.stderr)
        return 1
    print('Downloading the Arabic model (about 33 MB) if needed...')
    try:
        Model('ar')
    except OSError as error:
        print(f'mustamli: could not get the model: {error}', file=sys.stderr)
        print('Check the internet connection and run mustamli setup again.', file=sys.stderr)
        return 1
    print('The Arabic model is ready.')
    command = toggle_command()
    if not is_cinnamon():
        print_manual_shortcut(command)
        return 0
    try:
        return register_cinnamon(command, shortcut)
    except (OSError, ValueError, GsettingsError) as error:
        print(f'mustamli: could not add the shortcut automatically: {error}', file=sys.stderr)
        print_manual_shortcut(command)
        return 1
