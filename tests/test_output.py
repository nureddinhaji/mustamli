import re
import subprocess

import pytest

from mustamli import output
from mustamli.config import Config
from mustamli.output import TERMINAL_PATTERN, active_window_is_terminal


def test_terminal_pattern_matches_whole_class_names():
    pattern = re.compile(TERMINAL_PATTERN, re.IGNORECASE)
    assert pattern.match('Gnome-terminal')
    assert pattern.match('konsole')
    assert pattern.match('org.wezfurlong.wezterm')
    assert not pattern.match('firefox')
    assert not pattern.match('gnome-terminal-preferences')


def fake_xdotool(tmp_path, monkeypatch, active, terminals):
    script = tmp_path / 'xdotool'
    script.write_text(
        '#!/bin/sh\n'
        f'if [ "$1" = getactivewindow ]; then echo {active}; exit 0; fi\n'
        f'if [ "$1 $2" = "search --class" ]; then printf "%s\\n" {terminals}; exit 0; fi\n'
        'exit 1\n'
    )
    script.chmod(0o755)
    monkeypatch.setenv('PATH', f'{tmp_path}:/usr/bin:/bin')


def test_active_terminal_is_detected(tmp_path, monkeypatch):
    fake_xdotool(tmp_path, monkeypatch, '77594631', '79691777 77594631')
    assert active_window_is_terminal()


def test_other_window_is_not_a_terminal(tmp_path, monkeypatch):
    fake_xdotool(tmp_path, monkeypatch, '125829128', '79691777 77594631')
    assert not active_window_is_terminal()


def test_no_active_window_is_not_a_terminal(tmp_path, monkeypatch):
    fake_xdotool(tmp_path, monkeypatch, '""', '""')
    assert not active_window_is_terminal()


class FakeXclip:
    def __init__(self, clipboard, targets=b'TARGETS\nUTF8_STRING\n', read_code=0, changed_to=None, hangs=False):
        self.clipboard = clipboard
        self.targets = targets
        self.read_code = read_code
        self.changed_to = changed_to
        self.hangs = hangs
        self.steps = []

    def __call__(self, args, **kwargs):
        if args[0] == 'xdotool':
            self.steps.append(' '.join(args))
            if self.changed_to is not None:
                self.clipboard = self.changed_to
        elif args[-1] == 'TARGETS':
            self.steps.append('read targets')
            if self.hangs:
                raise subprocess.TimeoutExpired(args, 2)
            return subprocess.CompletedProcess(args, 0, self.targets, b'')
        elif args[-1] == 'UTF8_STRING':
            self.steps.append('read text')
            return subprocess.CompletedProcess(args, self.read_code, self.clipboard, b'')
        else:
            self.steps.append('copy')
            self.clipboard = kwargs['input']
        return subprocess.CompletedProcess(args, 0, b'', b'')


def run_deliver(monkeypatch, fake, settings, is_terminal=False):
    monkeypatch.setattr(output.subprocess, 'run', fake)
    monkeypatch.setattr(output.time, 'sleep', lambda seconds: None)
    monkeypatch.setattr(output, 'active_window_is_terminal', lambda: is_terminal)
    output.deliver('نص', settings)
    return fake.steps


PASTE = 'xdotool key --clearmodifiers ctrl+v'


@pytest.mark.parametrize(('is_terminal', 'keys'), [(True, 'ctrl+shift+v'), (False, 'ctrl+v')])
def test_paste_uses_the_terminal_shortcut_only_in_terminals(monkeypatch, is_terminal, keys):
    fake = FakeXclip(b'old')
    assert run_deliver(monkeypatch, fake, Config(), is_terminal) == ['copy', f'xdotool key --clearmodifiers {keys}']
    assert fake.clipboard == 'نص'.encode()


def test_clipboard_mode_only_copies(monkeypatch):
    fake = FakeXclip(b'old')
    assert run_deliver(monkeypatch, fake, Config(mode='clipboard', restore_clipboard=True)) == ['copy']
    assert fake.clipboard == 'نص'.encode()


def test_previous_text_is_restored_after_pasting(monkeypatch):
    fake = FakeXclip('قديم'.encode())
    steps = run_deliver(monkeypatch, fake, Config(restore_clipboard=True))
    assert steps == ['read targets', 'read text', 'copy', PASTE, 'read targets', 'read text', 'copy']
    assert fake.clipboard == 'قديم'.encode()


def test_empty_previous_text_is_restored(monkeypatch):
    fake = FakeXclip(b'')
    run_deliver(monkeypatch, fake, Config(restore_clipboard=True))
    assert fake.clipboard == b''


def test_something_copied_meanwhile_is_not_overwritten(monkeypatch):
    fake = FakeXclip(b'old', changed_to=b'new')
    run_deliver(monkeypatch, fake, Config(restore_clipboard=True))
    assert fake.clipboard == b'new'


def test_invalid_utf8_does_not_stop_the_paste(monkeypatch):
    fake = FakeXclip(b'\xff')
    steps = run_deliver(monkeypatch, fake, Config(restore_clipboard=True))
    assert PASTE in steps
    assert fake.clipboard == '\ufffd'.encode()


@pytest.mark.parametrize(
    'fake',
    [
        FakeXclip(b'', targets=b'TARGETS\nimage/png\n'),
        FakeXclip(b'', targets=b''),
        FakeXclip(b'/home/u/a.pdf', targets=b'TARGETS\nx-special/gnome-copied-files\ntext/uri-list\nUTF8_STRING\n'),
        FakeXclip(b'bold', targets=b'TARGETS\ntext/html\nUTF8_STRING\nSTRING\n'),
        FakeXclip(b'old', read_code=1),
        FakeXclip(b'old', hangs=True),
    ],
    ids=['image', 'empty clipboard', 'copied files', 'formatted text', 'owner gone', 'owner hangs'],
)
def test_unreadable_clipboard_is_not_restored(monkeypatch, fake):
    steps = run_deliver(monkeypatch, fake, Config(restore_clipboard=True))
    assert steps[-2:] == ['copy', PASTE]
    assert fake.clipboard == 'نص'.encode()


def test_gtk_plain_text_is_restored(monkeypatch):
    targets = b'TIMESTAMP\nTARGETS\nMULTIPLE\nSAVE_TARGETS\nUTF8_STRING\nCOMPOUND_TEXT\nTEXT\nSTRING\ntext/plain;charset=utf-8\ntext/plain\n'
    fake = FakeXclip(b'old', targets=targets)
    monkeypatch.setattr(output.subprocess, 'run', fake)
    assert output.read_clipboard() == 'old'


def test_stuck_xdotool_gives_up(tmp_path, monkeypatch):
    fake = tmp_path / 'xdotool'
    fake.write_text('#!/bin/sh\nexec sleep 30\n')
    fake.chmod(0o755)
    monkeypatch.setenv('PATH', f'{tmp_path}:/usr/bin:/bin')
    monkeypatch.setattr(output, 'COMMAND_TIMEOUT', 0.2)
    with pytest.raises(subprocess.TimeoutExpired):
        active_window_is_terminal()


def test_stuck_xclip_gives_up(tmp_path, monkeypatch):
    fake = tmp_path / 'xclip'
    fake.write_text('#!/bin/sh\nexec sleep 30\n')
    fake.chmod(0o755)
    monkeypatch.setenv('PATH', f'{tmp_path}:/usr/bin:/bin')
    monkeypatch.setattr(output, 'COMMAND_TIMEOUT', 0.2)
    with pytest.raises(subprocess.TimeoutExpired):
        output.copy('نص')
