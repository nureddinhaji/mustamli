import shlex

import pytest

from mustamli import setup
from mustamli.gvariant import list_literal, literal, parse
from mustamli.setup import CUSTOM_SCHEMA, KEYBINDINGS, find_conflict, free_slot, normalize, register_cinnamon

COMMAND = shlex.join(['/home/user/my tools/python', '-m', 'mustamli', 'toggle'])


class FakeGsettings:
    def __init__(self, custom_list, custom, system):
        self.values = {(KEYBINDINGS, 'custom-list'): list_literal(custom_list)}
        for slot, (name, command, binding) in custom.items():
            schema = CUSTOM_SCHEMA.format(slot)
            self.values[(schema, 'name')] = literal(name)
            self.values[(schema, 'command')] = literal(command)
            self.values[(schema, 'binding')] = list_literal(binding) if binding else '@as []'
        self.system = system
        self.writes = []

    def __call__(self, action, schema, key=None, value=None):
        if action == 'list-recursively':
            return '\n'.join(f'{schema} {name} {text}' for name, text in self.system.get(schema, []))
        if action == 'get':
            default = '@as []' if key == 'binding' else "''"
            return self.values.get((schema, key), default)
        self.writes.append((schema, key))
        self.values[(schema, key)] = value
        return ''

    def get(self, schema, key):
        return parse(self.values[(schema, key)])


SYSTEM = {
    KEYBINDINGS: [('custom-list', "['custom0']"), ('looking-glass-keybinding', "['<Super>l']")],
    f'{KEYBINDINGS}.wm': [('activate-window-menu', "['<Alt>space']"), ('move-to-workspace-1', '@as []')],
    f'{KEYBINDINGS}.media-keys': [('help', "['']"), ('mute', "['XF86AudioMute']")],
}


def test_normalize_ignores_modifier_names_and_order():
    assert normalize('<Primary><Alt>space') == normalize('<Control><Alt>Space')
    assert normalize('<Shift><Control><Alt>Tab') == normalize('<Control><Alt><Shift>Tab')
    assert normalize('<Ctrl><Mod4>d') == normalize('<Control><Super>D')
    assert normalize('<Control><Alt>space') != normalize('<Alt>space')


def test_find_conflict():
    bindings = [('first', ['']), ('second', []), ('third', ['<Alt>F1', '<Primary><Alt>space'])]
    assert find_conflict('<Control><Alt>space', bindings) == 'third'
    assert find_conflict('<Control><Alt>d', bindings) is None


def test_free_slot_fills_gaps():
    assert free_slot([]) == 'custom0'
    assert free_slot(['custom0', 'custom2']) == 'custom1'
    assert free_slot(['__dummy__', 'custom0']) == 'custom1'


def test_register_appends_a_new_slot():
    run = FakeGsettings(['custom1'], {'custom1': ('other', '/bin/true', ['<Super>t'])}, SYSTEM)
    assert register_cinnamon(COMMAND, None, run) == 0
    slot = CUSTOM_SCHEMA.format('custom0')
    assert run.get(slot, 'name') == 'مُستملي'
    assert run.get(slot, 'command') == COMMAND
    assert run.get(slot, 'binding') == ['<Control><Alt>space']
    assert run.get(KEYBINDINGS, 'custom-list') == ['custom1', 'custom0']
    assert run.writes[-1] == (KEYBINDINGS, 'custom-list')


def test_register_keeps_the_dummy_entry():
    run = FakeGsettings(['__dummy__'], {}, SYSTEM)
    assert register_cinnamon(COMMAND, '<Control><Alt>d', run) == 0
    assert run.get(KEYBINDINGS, 'custom-list') == ['__dummy__', 'custom0']


def test_register_twice_is_a_no_op(capsys):
    run = FakeGsettings(['custom0'], {'custom0': ('مُستملي', COMMAND, ['<Control><Alt>space'])}, SYSTEM)
    assert register_cinnamon(COMMAND, '<Control><Alt>d', run) == 0
    assert run.writes == []
    out = capsys.readouterr().out
    assert '<Control><Alt>space' in out
    assert 'Custom Shortcuts' in out


@pytest.mark.parametrize(
    ('shortcut', 'owner'),
    [
        ('<Control><Alt>space', 'إملاء'),
        ('<Alt>space', f'{KEYBINDINGS}.wm activate-window-menu'),
        ('<Super>L', f'{KEYBINDINGS} looking-glass-keybinding'),
    ],
)
def test_register_refuses_a_taken_shortcut(shortcut, owner, capsys):
    run = FakeGsettings(['custom0'], {'custom0': ('إملاء', '/x/imla.sh', ['<Primary><Alt>space'])}, SYSTEM)
    assert register_cinnamon(COMMAND, shortcut, run) == 1
    assert run.writes == []
    err = capsys.readouterr().err
    assert owner in err
    assert "--shortcut '<Control><Alt>d'" in err


def test_malformed_shortcut_is_rejected(monkeypatch, capsys):
    monkeypatch.setenv('XDG_SESSION_TYPE', 'x11')
    assert setup.main('Control+Alt+d') == 1
    assert 'Invalid shortcut' in capsys.readouterr().err


def test_wayland_is_rejected(monkeypatch):
    monkeypatch.setenv('XDG_SESSION_TYPE', 'wayland')
    assert setup.main() == 1


def test_no_way_to_notify_is_rejected(monkeypatch, capsys):
    monkeypatch.setenv('XDG_SESSION_TYPE', 'x11')
    monkeypatch.setattr(setup.shutil, 'which', lambda tool: tool)
    monkeypatch.setattr(setup, 'detect_backend', lambda: None)
    monkeypatch.setattr(setup, 'Model', lambda *args: pytest.fail('must stop before the download'))
    assert setup.main() == 1
    error = capsys.readouterr().err
    assert error.startswith('mustamli: notifications need')
    assert '0.7.10' in error
    assert 'libglib2.0-bin' in error


def test_old_notify_send_is_accepted_with_gdbus(monkeypatch):
    monkeypatch.setenv('XDG_SESSION_TYPE', 'x11')
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'XFCE')
    monkeypatch.setattr(setup.shutil, 'which', lambda tool: tool)
    monkeypatch.setattr(setup, 'detect_backend', lambda: 'gdbus')
    monkeypatch.setattr(setup, 'Model', lambda name: None)
    assert setup.main() == 0


def test_setup_registers_the_shortcut_on_cinnamon(monkeypatch):
    monkeypatch.setenv('XDG_SESSION_TYPE', 'x11')
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'X-Cinnamon')
    monkeypatch.setattr(setup.shutil, 'which', lambda tool: tool)
    monkeypatch.setattr(setup, 'detect_backend', lambda: 'notify-send')
    monkeypatch.setattr(setup, 'Model', lambda name: None)
    registered = []
    monkeypatch.setattr(
        setup, 'register_cinnamon', lambda command, shortcut: registered.append((command, shortcut)) or 0
    )
    assert setup.main('<Control><Alt>d') == 0
    assert registered == [(shlex.join([setup.sys.executable, '-m', 'mustamli', 'toggle']), '<Control><Alt>d')]


def test_missing_tools_are_listed_with_packages(monkeypatch, capsys):
    monkeypatch.setenv('XDG_SESSION_TYPE', 'x11')
    monkeypatch.setattr(setup.shutil, 'which', lambda tool: None if tool in ('xclip', 'xdotool') else tool)
    assert setup.main() == 1
    assert 'sudo apt install xclip xdotool' in capsys.readouterr().out


def test_gdbus_alone_is_enough_for_setup(monkeypatch):
    monkeypatch.setenv('XDG_SESSION_TYPE', 'x11')
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'X-Cinnamon')
    monkeypatch.setattr(setup.shutil, 'which', lambda tool: None if tool == 'notify-send' else tool)
    monkeypatch.setattr(setup, 'detect_backend', lambda: 'gdbus')
    monkeypatch.setattr(setup, 'Model', lambda name: None)
    monkeypatch.setattr(setup, 'register_cinnamon', lambda command, shortcut: 0)
    assert setup.main() == 0
