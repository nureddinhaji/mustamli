import re

import pytest

from mustamli import output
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


@pytest.mark.parametrize(('is_terminal', 'keys'), [(True, 'ctrl+shift+v'), (False, 'ctrl+v')])
def test_paste_uses_the_terminal_shortcut_only_in_terminals(monkeypatch, is_terminal, keys):
    calls = []
    monkeypatch.setattr(output.subprocess, 'run', lambda args, **kwargs: calls.append(args))
    monkeypatch.setattr(output.time, 'sleep', lambda seconds: None)
    monkeypatch.setattr(output, 'active_window_is_terminal', lambda: is_terminal)
    output.paste('نص')
    assert calls == [['xclip', '-selection', 'clipboard'], ['xdotool', 'key', '--clearmodifiers', keys]]
