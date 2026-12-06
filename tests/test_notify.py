import subprocess

import pytest

from mustamli import notify
from mustamli.notify import Notifier, detect_backend


def test_empty_body_raises():
    with pytest.raises(ValueError):
        Notifier().command('title', '', 0)


def test_command_replaces_the_stored_notification(monkeypatch):
    monkeypatch.setattr(notify, 'detect_backend', lambda: 'notify-send')
    notifier = Notifier()
    notifier.notification_id = '42'
    command = notifier.command('title', 'body', 3000)
    assert command[command.index('-r') + 1] == '42'
    assert command[-3:] == ['--', 'title', 'body']


@pytest.mark.parametrize('backend', ['notify-send', 'gdbus'])
def test_nul_characters_are_dropped(monkeypatch, backend):
    monkeypatch.setattr(notify, 'detect_backend', lambda: backend)
    command = Notifier().command('ti\0tle', 'bo\0dy', 0)
    assert not any('\0' in part for part in command)
    assert 'body' in ' '.join(command)


def test_missing_notify_send_does_not_raise(monkeypatch):
    monkeypatch.setenv('PATH', '')
    notifier = Notifier()
    notifier.show('title', 'body')
    assert notifier.notification_id == '0'


def test_error_with_empty_message_uses_the_class_name(monkeypatch):
    shown = []
    notifier = Notifier()
    monkeypatch.setattr(notifier, 'show', lambda *args: shown.append(args))
    notifier.error(KeyError())
    assert shown[0][1] == 'KeyError'


def fake_tools(tmp_path, monkeypatch, tools):
    for name, script in tools.items():
        path = tmp_path / name
        path.write_text(f'#!/bin/sh\n{script}\n')
        path.chmod(0o755)
    monkeypatch.setenv('PATH', str(tmp_path))


OLD_HELP = 'echo "  -u, --urgency=LEVEL"'
NEW_HELP = 'echo "  -r, --replace-id=REPLACE_ID"'


@pytest.mark.parametrize(
    ('tools', 'backend'),
    [
        ({'notify-send': NEW_HELP, 'gdbus': ''}, 'notify-send'),
        ({'notify-send': OLD_HELP, 'gdbus': ''}, 'gdbus'),
        ({'gdbus': ''}, 'gdbus'),
        ({'notify-send': OLD_HELP}, None),
        ({}, None),
    ],
    ids=['libnotify 0.7.10+', 'libnotify 0.7.9', 'no notify-send', 'no gdbus', 'nothing'],
)
def test_backend_is_detected(tmp_path, monkeypatch, tools, backend):
    fake_tools(tmp_path, monkeypatch, tools)
    assert detect_backend() == backend


def test_gdbus_command_types_every_argument(monkeypatch):
    monkeypatch.setattr(notify, 'detect_backend', lambda: 'gdbus')
    notifier = Notifier()
    notifier.notification_id = '241'
    command = notifier.command("عنوان 'مقتبس'", 'سطر\nثانٍ', 3000)
    assert command[:9] == [
        'gdbus',
        'call',
        '--session',
        '--dest',
        'org.freedesktop.Notifications',
        '--object-path',
        '/org/freedesktop/Notifications',
        '--method',
        'org.freedesktop.Notifications.Notify',
    ]
    assert command[9:] == [
        "'مُستملي'",
        'uint32 241',
        "''",
        "'عنوان \\'مقتبس\\''",
        "'سطر\nثانٍ'",
        '@as []',
        '@a{sv} {}',
        'int32 3000',
    ]


def test_gdbus_reply_id_is_used_for_the_next_notification(tmp_path, monkeypatch):
    log = tmp_path / 'calls'
    fake_tools(
        tmp_path,
        monkeypatch,
        {'notify-send': OLD_HELP, 'gdbus': f'echo "$@" >> {log}; echo "(uint32 241,)"'},
    )
    notifier = Notifier()
    notifier.show('أول', 'نص')
    notifier.show('ثانٍ', 'نص')
    first, second = log.read_text().splitlines()
    assert ' uint32 0 ' in first
    assert ' uint32 241 ' in second


def test_gdbus_failure_keeps_the_old_id(tmp_path, monkeypatch):
    fake_tools(tmp_path, monkeypatch, {'gdbus': 'echo "Error: GDBus.Error" >&2; exit 1'})
    notifier = Notifier()
    notifier.notification_id = '9'
    notifier.show('title', 'body')
    assert notifier.notification_id == '9'


def test_no_backend_skips_notifications_quietly(monkeypatch, caplog):
    monkeypatch.setattr(notify, 'detect_backend', lambda: None)
    monkeypatch.setattr(notify.subprocess, 'run', lambda *args, **kwargs: pytest.fail('must not run anything'))
    notifier = Notifier()
    notifier.show('title', 'body')
    notifier.error(RuntimeError('x'))
    assert [record.getMessage() for record in caplog.records] == [
        'no notifications: neither notify-send 0.7.10 or newer nor gdbus was found'
    ]


def test_detection_survives_a_stuck_notify_send(tmp_path, monkeypatch):
    fake_tools(tmp_path, monkeypatch, {'notify-send': '', 'gdbus': ''})

    def stuck(args, **kwargs):
        raise subprocess.TimeoutExpired(args, kwargs['timeout'])

    monkeypatch.setattr(notify.subprocess, 'run', stuck)
    assert detect_backend() == 'gdbus'
