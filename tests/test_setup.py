import shlex

import pytest

from mustamli import setup
from mustamli.gvariant import list_literal, literal, parse
from mustamli.setup import (
    CUSTOM_SCHEMA,
    KEYBINDINGS,
    current_binding,
    find_conflict,
    free_slot,
    is_ours,
    normalize,
    register_cinnamon,
    remove_cinnamon,
)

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
        self.actions = []

    def __call__(self, action, schema, key=None, value=None):
        if action == 'list-recursively':
            return '\n'.join(f'{schema} {name} {text}' for name, text in self.system.get(schema, []))
        if action == 'get':
            default = '@as []' if key == 'binding' else "''"
            return self.values.get((schema, key), default)
        self.actions.append((action, schema, key))
        if action == 'reset':
            self.values.pop((schema, key), None)
            return ''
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
    assert register_cinnamon(COMMAND, None, run) == 0
    assert run.writes == []
    assert capsys.readouterr().out == 'Shortcut: <Control><Alt>space\n'


OLD_COMMAND = shlex.join(['/usr/bin/python3', '-m', 'mustamli', 'toggle'])


@pytest.mark.parametrize(
    ('custom_list', 'touched'),
    [(['custom0'], ['custom0', '__dummy__']), (['__dummy__', 'custom0'], ['custom0'])],
)
def test_change_moves_the_key_then_touches_the_list(custom_list, touched, capsys):
    run = FakeGsettings(custom_list, {'custom0': ('مُستملي', COMMAND, ['<Control><Alt>space'])}, SYSTEM)
    assert register_cinnamon(COMMAND, '<Control><Alt>d', run) == 0
    slot = CUSTOM_SCHEMA.format('custom0')
    assert run.writes == [(slot, 'binding'), (KEYBINDINGS, 'custom-list')]
    assert run.get(slot, 'binding') == ['<Control><Alt>d']
    assert run.get(KEYBINDINGS, 'custom-list') == touched
    assert capsys.readouterr().out == 'Shortcut: <Control><Alt>d\n'


def test_entry_from_an_older_install_gets_the_current_command():
    run = FakeGsettings(['custom0'], {'custom0': ('مُستملي', OLD_COMMAND, ['<Control><Alt>space'])}, SYSTEM)
    assert register_cinnamon(COMMAND, None, run) == 0
    slot = CUSTOM_SCHEMA.format('custom0')
    assert run.writes == [(slot, 'command'), (KEYBINDINGS, 'custom-list')]
    assert run.get(slot, 'command') == COMMAND
    assert run.get(slot, 'binding') == ['<Control><Alt>space']


def test_setting_the_same_key_only_reloads_the_list():
    run = FakeGsettings(['custom0'], {'custom0': ('مُستملي', COMMAND, ['<Control><Alt>space'])}, SYSTEM)
    assert register_cinnamon(COMMAND, '<Control><Alt>space', run) == 0
    assert run.writes == [(KEYBINDINGS, 'custom-list')]


def test_setup_with_a_key_updates_key_and_command_with_one_reload(capsys):
    run = FakeGsettings(['custom0'], {'custom0': ('مُستملي', OLD_COMMAND, ['<Control><Alt>space'])}, SYSTEM)
    assert register_cinnamon(COMMAND, '<Control><Alt>d', run) == 0
    slot = CUSTOM_SCHEMA.format('custom0')
    assert run.writes == [(slot, 'binding'), (slot, 'command'), (KEYBINDINGS, 'custom-list')]
    assert f'The shortcut now runs: {COMMAND}' in capsys.readouterr().out


def test_shortcut_command_keeps_the_python_the_entry_runs(monkeypatch):
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'X-Cinnamon')
    run = FakeGsettings(['custom0'], {'custom0': ('مُستملي', OLD_COMMAND, ['<Control><Alt>space'])}, SYSTEM)
    assert setup.shortcut('<Control><Alt>d', run) == 0
    assert run.get(CUSTOM_SCHEMA.format('custom0'), 'command') == OLD_COMMAND
    assert current_binding(run) == ['<Control><Alt>d']


def test_key_of_a_second_mustamli_entry_is_not_a_conflict():
    custom = {
        'custom0': ('a', '/x/python -m mustamli toggle', ['<Control><Alt>j']),
        'custom1': ('b', '/y/python -m mustamli toggle', ['<Control><Alt>k']),
    }
    run = FakeGsettings(['custom0', 'custom1'], custom, SYSTEM)
    assert register_cinnamon(None, '<Control><Alt>k', run) == 0
    assert run.get(CUSTOM_SCHEMA.format('custom0'), 'binding') == ['<Control><Alt>k']


def test_setting_our_own_key_again_is_not_a_conflict():
    run = FakeGsettings(['custom0'], {'custom0': ('مُستملي', COMMAND, ['<Primary><Alt>space'])}, SYSTEM)
    assert register_cinnamon(COMMAND, '<Control><Alt>space', run) == 0
    assert run.get(CUSTOM_SCHEMA.format('custom0'), 'binding') == ['<Control><Alt>space']


def test_change_to_a_key_used_elsewhere_writes_nothing(capsys):
    custom = {
        'custom0': ('مُستملي', COMMAND, ['<Control><Alt>space']),
        'custom1': ('other', '/bin/true', ['<Super>t']),
    }
    run = FakeGsettings(['custom0', 'custom1'], custom, SYSTEM)
    assert register_cinnamon(COMMAND, '<Super>T', run) == 1
    assert run.writes == []
    assert 'already used by other' in capsys.readouterr().err


@pytest.mark.parametrize(
    ('command', 'ours'),
    [
        (COMMAND, True),
        (OLD_COMMAND, True),
        ('/home/user/.local/bin/mustamli toggle', True),
        ('env LANG=C /x/python -m mustamli toggle', True),
        ('/x/python -P -m mustamli toggle', True),
        ('mustamli toggle', True),
        ('/opt/notmustamli toggle', False),
        ("bash -c 'mustamli toggle'", False),
        ('/x/python -m mustamli toggle --extra', False),
        ("/x/python -m 'mustamli toggle", False),
        ('/x/imla.sh', False),
    ],
)
def test_is_ours(command, ours):
    assert is_ours(command) is ours


def test_remove_unlists_every_entry_of_ours_before_clearing_it():
    custom = {
        'custom0': ('مُستملي', OLD_COMMAND, ['<Control><Alt>space']),
        'custom1': ('other', '/bin/true', ['<Super>t']),
        'custom2': ('مُستملي', COMMAND, ['<Control><Alt>d']),
    }
    run = FakeGsettings(['custom0', '__dummy__', 'custom1', 'custom2'], custom, SYSTEM)
    assert remove_cinnamon(run)
    assert run.get(KEYBINDINGS, 'custom-list') == ['__dummy__', 'custom1']
    assert run.actions[0] == ('set', KEYBINDINGS, 'custom-list')
    assert run.actions[1:] == [
        ('reset', CUSTOM_SCHEMA.format(slot), key)
        for slot in ('custom0', 'custom2')
        for key in ('name', 'command', 'binding')
    ]
    assert run.get(CUSTOM_SCHEMA.format('custom1'), 'command') == '/bin/true'
    assert current_binding(run) is None


def test_remove_without_an_entry_changes_nothing():
    run = FakeGsettings(['custom1'], {'custom1': ('other', '/bin/true', ['<Super>t'])}, SYSTEM)
    assert not remove_cinnamon(run)
    assert run.actions == []


def test_current_binding():
    run = FakeGsettings(['custom0'], {'custom0': ('other', '/bin/true', ['<Super>t'])}, SYSTEM)
    assert current_binding(run) is None
    run = FakeGsettings(['__dummy__', 'custom3'], {'custom3': ('مُستملي', OLD_COMMAND, [])}, SYSTEM)
    assert current_binding(run) == []


@pytest.mark.parametrize(
    ('accelerator', 'code', 'out'),
    [(None, 0, 'no key set\n'), ('<Control><Alt>d', 0, 'Shortcut: <Control><Alt>d\n'), ('Ctrl+d', 1, '')],
)
def test_shortcut_command_on_cinnamon(monkeypatch, capsys, accelerator, code, out):
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'X-Cinnamon')
    run = FakeGsettings(['custom0'], {'custom0': ('مُستملي', setup.toggle_command(), [])}, SYSTEM)
    assert setup.shortcut(accelerator, run) == code
    assert capsys.readouterr().out == out


def test_shortcut_command_without_an_entry_adds_one(monkeypatch, capsys):
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'X-Cinnamon')
    run = FakeGsettings([], {}, SYSTEM)
    assert setup.shortcut(None, run) == 0
    assert capsys.readouterr().out == 'not set\n'
    assert setup.shortcut('<Control><Alt>d', run) == 0
    assert current_binding(run) == ['<Control><Alt>d']


def test_shortcut_command_elsewhere_prints_the_manual_way(monkeypatch, capsys):
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'GNOME')
    assert setup.shortcut('<Control><Alt>d', lambda *args: pytest.fail('must not touch gsettings')) == 1
    assert setup.toggle_command() in capsys.readouterr().out


def test_shortcut_command_reports_gsettings_errors(monkeypatch, capsys):
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'X-Cinnamon')

    def failing(*args):
        raise setup.GsettingsError('gsettings failed: No such schema')

    assert setup.shortcut(None, failing) == 1
    assert 'mustamli: could not change the shortcut' in capsys.readouterr().err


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
    assert "mustamli shortcut '<Control><Alt>d'" in err


def test_malformed_shortcut_is_rejected(monkeypatch, capsys):
    monkeypatch.setenv('XDG_SESSION_TYPE', 'x11')
    assert setup.main('Control+Alt+d') == 1
    assert 'mustamli: invalid shortcut' in capsys.readouterr().err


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
    assert registered == [(shlex.join([setup.sys.executable, '-P', '-m', 'mustamli', 'toggle']), '<Control><Alt>d')]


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


@pytest.mark.parametrize(
    ('accelerator', 'valid'),
    [
        ('<Control><Alt>space', True),
        ('<Primary><Mod4>F1', True),
        ('<ctrl><SHIFT>KP_Enter', True),
        ('<Contrl><Alt>d', False),
        ('<Foo>bar', False),
        ('<Control>ع', False),
        ('<Control><Alt>', False),
        ('Ctrl+d', False),
    ],
)
def test_shortcut_pattern_accepts_only_modifiers_cinnamon_knows(accelerator, valid):
    assert bool(setup.SHORTCUT_PATTERN.fullmatch(accelerator)) is valid


def test_gsettings_failure_carries_its_own_message(tmp_path, monkeypatch):
    fake = tmp_path / 'gsettings'
    fake.write_text("#!/bin/sh\necho 'No such schema “org.cinnamon”' >&2\nexit 1\n")
    fake.chmod(0o755)
    monkeypatch.setenv('PATH', f'{tmp_path}:/usr/bin:/bin')
    with pytest.raises(setup.GsettingsError, match='gsettings failed: No such schema “org.cinnamon”'):
        setup.gsettings('get', 'org.cinnamon', 'x')


def test_stuck_gsettings_gives_up(tmp_path, monkeypatch):
    fake = tmp_path / 'gsettings'
    fake.write_text('#!/bin/sh\nexec sleep 30\n')
    fake.chmod(0o755)
    monkeypatch.setenv('PATH', f'{tmp_path}:/usr/bin:/bin')
    monkeypatch.setattr(setup, 'GSETTINGS_TIMEOUT', 0.2)
    with pytest.raises(setup.GsettingsError, match='did not answer'):
        setup.gsettings('get', 'org.cinnamon', 'x')
