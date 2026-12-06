import subprocess
from pathlib import Path

import pytest

from mustamli import doctor
from mustamli.config import Config, ConfigError


@pytest.fixture
def healthy(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_SESSION_TYPE', 'x11')
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'X-Cinnamon')
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setattr(doctor.shutil, 'which', lambda tool: f'/usr/bin/{tool}')
    monkeypatch.setattr(doctor, 'detect_backend', lambda: 'notify-send')
    monkeypatch.setattr(doctor, 'Model', lambda name, offline: None)
    monkeypatch.setattr(doctor.Recorder, 'resolve_microphone', staticmethod(lambda name: name))
    monkeypatch.setattr(doctor, 'current_entry', lambda: entry(['<Control><Alt>space']))
    monkeypatch.setattr(doctor, 'send', lambda command: None)


def entry(binding, command='/usr/bin/python3 -m mustamli toggle'):
    return {'name': 'مُستملي', 'command': command, 'binding': binding}


def stale_shortcut(monkeypatch):
    monkeypatch.setattr(doctor, 'current_entry', lambda: entry(['<Super>d'], '/gone/python -m mustamli toggle'))
    monkeypatch.setattr(doctor.shutil, 'which', lambda tool: None if tool == '/gone/python' else tool)


def stale_autostart(monkeypatch):
    monkeypatch.setattr(doctor.autostart, 'is_enabled', lambda: True)
    monkeypatch.setattr(doctor.autostart, 'missing_program', lambda: '/gone/python')


def run(capsys):
    code = doctor.main()
    return code, capsys.readouterr().out


def test_everything_passing(healthy, capsys):
    code, out = run(capsys)
    assert code == 0
    assert '✓ session: X11\n' in out
    assert '✓ model: Arabic model ready\n' in out
    assert '✓ settings: defaults (no settings file)\n' in out
    assert '· microphone: system default\n' in out
    assert '✓ shortcut: <Control><Alt>space\n' in out
    assert '· daemon: not running (starts at the first press)\n' in out
    assert '· autostart: off\n' in out
    assert '· versions: mustamli ' in out
    assert 'fix:' not in out
    assert out.endswith('All checks passed.\n')


@pytest.mark.parametrize(
    ('breakage', 'line', 'fix'),
    [
        (lambda m: m.setenv('XDG_SESSION_TYPE', 'wayland'), '✗ session: wayland', 'log in to an X11 session'),
        (
            lambda m: m.setattr(doctor.shutil, 'which', lambda tool: None if tool == 'xclip' else tool),
            '✗ commands: missing xclip',
            'sudo apt install xclip',
        ),
        (lambda m: m.setattr(doctor, 'detect_backend', lambda: None), '✗ notifications:', 'libglib2.0-bin'),
        (lambda m: m.setattr(doctor, 'Model', missing_model), '✗ model: ar: missing', 'mustamli setup'),
        (lambda m: m.setattr(doctor, 'current_entry', lambda: None), '✗ shortcut: not set', 'mustamli shortcut'),
        (
            lambda m: m.setattr(doctor, 'current_entry', lambda: entry([])),
            '✗ shortcut: no key set',
            'mustamli shortcut',
        ),
        (stale_shortcut, '✗ shortcut: it runs /gone/python, which no longer exists', 'mustamli setup'),
        (stale_autostart, '✗ autostart: on, but it runs /gone/python, which no longer exists', 'mustamli autostart on'),
        (
            lambda m: m.setattr(doctor.config, 'config_path', lambda: Path('/')),
            '✗ settings: [Errno 21] Is a directory',
            'then run: mustamli config',
        ),
    ],
)
def test_one_problem_is_named_with_its_fix(healthy, monkeypatch, capsys, breakage, line, fix):
    breakage(monkeypatch)
    code, out = run(capsys)
    assert code == 1
    lines = out.splitlines()
    failed = [index for index, text in enumerate(lines) if text.startswith('✗')]
    assert len(failed) == 1
    assert lines[failed[0]].startswith(line)
    assert lines[failed[0] + 1].startswith('  fix: ')
    assert fix in lines[failed[0] + 1]
    assert out.endswith('1 problem found.\n')


def missing_model(name, offline):
    raise FileNotFoundError(f'{name}: missing or corrupt cached model in offline mode')


def test_invalid_settings_skip_the_microphone(healthy, monkeypatch, capsys):
    def broken(path):
        raise ConfigError('config.toml: [recording] sounds must be true or false')

    monkeypatch.setattr(doctor.config, 'load', broken)
    code, out = run(capsys)
    assert code == 1
    assert '✗ settings: config.toml: [recording] sounds must be true or false\n  fix: edit ' in out
    assert 'microphone' not in out


@pytest.mark.parametrize(
    ('current', 'line'),
    [
        ('alsa_input.usb.7', '✓ microphone: alsa_input.usb.7\n'),
        ('alsa_input.usb.2', '✓ microphone: alsa_input.usb.2 (saved as alsa_input.usb.7)\n'),
    ],
)
def test_microphone_shows_its_current_name(healthy, monkeypatch, capsys, current, line):
    monkeypatch.setattr(doctor.config, 'load', lambda path: Config(microphone='alsa_input.usb.7'))
    monkeypatch.setattr(doctor.Recorder, 'resolve_microphone', staticmethod(lambda name: current))
    assert run(capsys)[1].count(line) == 1


def test_unknown_microphone_is_a_problem(healthy, monkeypatch, capsys):
    def unknown(name):
        raise RuntimeError(f'microphone "{name}" not found; run: mustamli devices')

    monkeypatch.setattr(doctor.config, 'load', lambda path: Config(microphone='gone'))
    monkeypatch.setattr(doctor.Recorder, 'resolve_microphone', staticmethod(unknown))
    code, out = run(capsys)
    assert code == 1
    assert '✗ microphone: microphone "gone" not found' in out


def test_two_problems_are_counted(healthy, monkeypatch, capsys):
    monkeypatch.setenv('XDG_SESSION_TYPE', 'wayland')
    monkeypatch.setattr(doctor, 'detect_backend', lambda: None)
    code, out = run(capsys)
    assert code == 1
    assert out.endswith('2 problems found.\n')


def test_information_lines_never_fail(healthy, monkeypatch, capsys):
    monkeypatch.setenv('XDG_CURRENT_DESKTOP', 'GNOME')

    def unreachable(command):
        raise SystemExit('XDG_RUNTIME_DIR is not set; mustamli needs a desktop session')

    monkeypatch.setattr(doctor, 'send', unreachable)
    monkeypatch.setattr(doctor.autostart, 'is_enabled', lambda: True)
    code, out = run(capsys)
    assert code == 0
    assert '· shortcut: add a keyboard shortcut in your desktop settings that runs: ' in out
    assert '· daemon: not reachable: XDG_RUNTIME_DIR is not set' in out
    assert '· autostart: on\n' in out


def test_unreadable_shortcut_is_a_problem(healthy, monkeypatch, capsys):
    def failing():
        raise subprocess.CalledProcessError(1, ['gsettings'])

    monkeypatch.setattr(doctor, 'current_entry', failing)
    code, out = run(capsys)
    assert code == 1
    assert '✗ shortcut: could not read it:' in out
    assert 'fix: check that gsettings works' in out
