import configparser
import shlex
import sys

import pytest

from mustamli import autostart

PYTHON = '/home/user/.local/share/uv/tools/mustamli/bin/python'


@pytest.fixture(autouse=True)
def config_home(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    return tmp_path


def test_enable_writes_a_desktop_entry_into_a_new_folder(config_home):
    autostart.enable(PYTHON)
    path = config_home / 'autostart' / 'mustamli.desktop'
    assert autostart.desktop_file() == path
    entry = configparser.ConfigParser(interpolation=None)
    entry.optionxform = str
    entry.read(path, encoding='utf-8')
    section = entry['Desktop Entry']
    assert section['Type'] == 'Application'
    assert section['Name[ar]'] == 'مُستملي'
    assert section['TryExec'] == PYTHON
    assert shlex.split(section['Exec']) == [PYTHON, '-P', '-m', 'mustamli', 'start']
    assert section['X-GNOME-Autostart-enabled'] == 'true'
    assert 'NoDisplay' not in section
    assert autostart.is_enabled()


@pytest.mark.parametrize(
    'python', ['/home/my user/python', "/x/it's/python", '/x/$HOME/python', '/x/a=b/python', '/x/100%/python']
)
def test_unsafe_python_path_is_refused(python):
    with pytest.raises(ValueError, match='spaces or symbols'):
        autostart.enable(python)
    assert not autostart.desktop_file().exists()


def test_disable_is_idempotent():
    autostart.enable(PYTHON)
    autostart.disable()
    autostart.disable()
    assert not autostart.is_enabled()


@pytest.mark.parametrize(
    ('line', 'enabled'),
    [
        ('X-GNOME-Autostart-enabled=false', False),
        ('X-GNOME-Autostart-enabled=0', False),
        ('X-GNOME-Autostart-enabled=False', False),
        ('X-GNOME-Autostart-enabled=no', False),
        ('X-GNOME-Autostart-enabled=1', True),
        ('Hidden=true', False),
        ('Hidden=false', True),
        ('hidden=true', True),
        ('Hidden=yes', True),
    ],
)
def test_switched_off_in_startup_applications(line, enabled):
    autostart.enable(PYTHON)
    path = autostart.desktop_file()
    text = path.read_text(encoding='utf-8').replace('X-GNOME-Autostart-enabled=true\n', '')
    path.write_text(f'{text}{line}\n', encoding='utf-8')
    assert autostart.is_enabled() is enabled
    autostart.enable(PYTHON)
    assert autostart.is_enabled()


@pytest.mark.parametrize('content', [b'no header\n', b'[Other]\nHidden=true\n', b'[Desktop Entry]\n\xff\n'])
def test_unreadable_entry_counts_as_on(content):
    path = autostart.desktop_file()
    path.parent.mkdir()
    path.write_bytes(content)
    assert autostart.is_enabled()


def test_missing_program_names_a_python_that_is_gone(tmp_path):
    assert autostart.missing_program() is None
    autostart.enable(sys.executable)
    assert autostart.missing_program() is None
    autostart.enable(str(tmp_path / 'gone' / 'python3'))
    assert autostart.missing_program() == str(tmp_path / 'gone' / 'python3')
