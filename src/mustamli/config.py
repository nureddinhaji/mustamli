import difflib
import tomllib
from dataclasses import dataclass

from platformdirs import user_config_path

SECTIONS = {
    'recording': {'max_seconds': int, 'microphone': str, 'sounds': bool},
    'output': {'mode': str, 'restore_clipboard': bool},
    'text': {'arabic_digits': bool, 'replacements': dict},
}
RANGES = {'max_seconds': (10, 1200)}
CHOICES = {'mode': ('paste', 'clipboard')}
TYPE_NAMES = {int: 'a whole number', str: 'text in quotes', bool: 'true or false', dict: 'a table'}
# Section headers stay uncommented, so uncommenting one setting is enough to change it.
TEMPLATE = """\
## mustamli settings. To change a setting, remove the "# " at the start of its line.
## Changes apply from the next recording. Check this file with: mustamli config

[recording]
# max_seconds = 300        # stop by itself after this many seconds, 10 to 1200
# microphone = ""          # a name from: mustamli devices; empty means the system default
# sounds = false           # a short tone when recording starts and stops

[output]
# mode = "paste"             # "paste" at the cursor, or "clipboard" to only copy the text
# restore_clipboard = false  # after pasting, put back the text the clipboard held before

[text]
# arabic_digits = false    # write 1452 as ١٤٥٢ and 3.5 as ٣٫٥

## Replace a spoken phrase with other text, in this order. "\\n" starts a new line.
[text.replacements]
# "سطر جديد" = "\\n"
"""


@dataclass(frozen=True)
class Config:
    max_seconds: int = 300
    microphone: str = ''
    sounds: bool = False
    mode: str = 'paste'
    restore_clipboard: bool = False
    arabic_digits: bool = False
    replacements: tuple[tuple[str, str], ...] = ()


class ConfigError(ValueError):
    pass


def config_path():
    return user_config_path('mustamli') / 'config.toml'


def write_template(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open('x', encoding='utf-8') as file:
            file.write(TEMPLATE)
    except FileExistsError:
        return False
    return True


def suggestion(name, allowed):
    close = difflib.get_close_matches(name, allowed, n=1)
    return f'; did you mean "{close[0]}"?' if close else ''


def section_of(key):
    return next((section for section, keys in SECTIONS.items() if key in keys), None)


def read_section(name, section, table, values):
    keys = SECTIONS[section]
    for key, value in table.items():
        if key not in keys:
            raise ConfigError(f'{name}: unknown setting "{key}" in [{section}]{suggestion(key, keys)}')
        expected = keys[key]
        if type(value) is not expected:
            raise ConfigError(f'{name}: [{section}] {key} must be {TYPE_NAMES[expected]}')
        if key in RANGES:
            low, high = RANGES[key]
            if not low <= value <= high:
                raise ConfigError(f'{name}: [{section}] {key} must be from {low} to {high}')
        if key in CHOICES and value not in CHOICES[key]:
            choices = ' or '.join(f'"{choice}"' for choice in CHOICES[key])
            raise ConfigError(f'{name}: [{section}] {key} must be {choices}')
        values[key] = value


def read_replacements(name, table):
    for phrase, replacement in table.items():
        if not phrase.strip():
            raise ConfigError(f'{name}: [text.replacements] has an empty phrase')
        if type(replacement) is not str:
            raise ConfigError(f'{name}: [text.replacements] "{phrase}" must be text in quotes')
    # The model separates words by single spaces, so a stray or double space would never match.
    return tuple((' '.join(phrase.split()), replacement) for phrase, replacement in table.items())


def load(path=None):
    path = path or config_path()
    try:
        with path.open('rb') as file:
            data = tomllib.load(file)
    except FileNotFoundError:
        return Config()
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f'{path.name}: {error}') from None
    values = {}
    for section, table in data.items():
        if section in SECTIONS and type(table) is not dict:
            raise ConfigError(f'{path.name}: [{section}] must be a section header, not a value')
        if type(table) is not dict:
            home = section_of(section)
            where = f'under [{home}]' if home else 'inside a section'
            raise ConfigError(f'{path.name}: {section} must be {where}')
        if section not in SECTIONS:
            raise ConfigError(f'{path.name}: unknown section [{section}]{suggestion(section, SECTIONS)}')
        read_section(path.name, section, table, values)
    if 'replacements' in values:
        values['replacements'] = read_replacements(path.name, values['replacements'])
    return Config(**values)
