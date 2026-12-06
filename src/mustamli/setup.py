import ast
import os
import re
import shlex
import shutil
import subprocess
import sys

from tinyasr import Model

TOOLS = {'arecord': 'alsa-utils', 'xclip': 'xclip', 'xdotool': 'xdotool', 'notify-send': 'libnotify-bin'}
NAME = 'مُستملي'
DEFAULT_SHORTCUT = '<Control><Alt>space'
EXAMPLE = "mustamli setup --shortcut '<Control><Alt>d'"
SHORTCUT_PATTERN = re.compile(r'(<\w+>)+\w+')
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


def gsettings(*args):
    return subprocess.run(['gsettings', *args], capture_output=True, text=True, check=True).stdout.strip()


def parse(value):
    return ast.literal_eval(value.removeprefix('@as '))


def literal(text):
    return "'" + text.replace('\\', '\\\\').replace("'", "\\'") + "'"


def list_literal(items):
    return '[' + ', '.join(map(literal, items)) + ']'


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


def register_cinnamon(command, shortcut, run=gsettings):
    custom_list = parse(run('get', KEYBINDINGS, 'custom-list'))
    entries = custom_entries(custom_list, run)
    for entry in entries.values():
        if entry['command'] == command:
            print(f'The shortcut is already registered: {", ".join(entry["binding"]) or "no key set"}')
            if shortcut:
                print('To change it, open System Settings > Keyboard > Shortcuts > Custom Shortcuts.')
            return 0
    shortcut = shortcut or DEFAULT_SHORTCUT
    custom = [(entry['name'] or slot, entry['binding']) for slot, entry in entries.items()]
    owner = find_conflict(shortcut, [*custom, *system_bindings(run)])
    if owner:
        print(f'{shortcut} is already used by {owner}. Choose another shortcut, for example:', file=sys.stderr)
        print(f'  {EXAMPLE}', file=sys.stderr)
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


def notify_send_can_replace():
    # -r arrived in libnotify 0.7.10; Ubuntu 22.04 and Mint 21 ship 0.7.9, where every notification would fail.
    help_text = subprocess.run(['notify-send', '--help'], check=False, capture_output=True, text=True).stdout
    return '--replace-id' in help_text


def print_manual_shortcut(command):
    print('Add a custom keyboard shortcut in your desktop settings that runs:')
    print(f'  {command}')


def main(shortcut=None):
    session = os.environ.get('XDG_SESSION_TYPE', '')
    if session != 'x11':
        print(f'mustamli supports X11 sessions only; this session is "{session or "unknown"}".', file=sys.stderr)
        return 1
    if shortcut is not None and not SHORTCUT_PATTERN.fullmatch(shortcut):
        print(f'Invalid shortcut {shortcut!r}. Example:', file=sys.stderr)
        print(f'  {EXAMPLE}', file=sys.stderr)
        return 1
    missing = [tool for tool in TOOLS if shutil.which(tool) is None]
    if missing:
        print(f'Missing commands: {", ".join(missing)}', file=sys.stderr)
        print(f'On Debian, Ubuntu or Linux Mint: sudo apt install {" ".join(TOOLS[tool] for tool in missing)}')
        print('On other distributions, install the packages that provide these commands.')
        return 1
    if not notify_send_can_replace():
        print('notify-send is too old: mustamli needs libnotify 0.7.10 or newer.', file=sys.stderr)
        print('Debian 12, Ubuntu 24.04, Linux Mint 22 and newer have it.', file=sys.stderr)
        return 1
    print('Downloading the Arabic model (about 33 MB) if needed...')
    try:
        Model('ar')
    except OSError as error:
        print(f'Could not get the model: {error}', file=sys.stderr)
        print('Check the internet connection and run mustamli setup again.', file=sys.stderr)
        return 1
    print('The Arabic model is ready.')
    command = shlex.join([sys.executable, '-m', 'mustamli', 'toggle'])
    if 'Cinnamon' not in os.environ.get('XDG_CURRENT_DESKTOP', ''):
        print_manual_shortcut(command)
        return 0
    try:
        return register_cinnamon(command, shortcut)
    except (OSError, subprocess.CalledProcessError) as error:
        print(f'Could not add the shortcut automatically: {error}', file=sys.stderr)
        print_manual_shortcut(command)
        return 1
