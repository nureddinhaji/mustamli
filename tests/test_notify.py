import pytest

from mustamli.notify import Notifier


def test_empty_body_raises():
    with pytest.raises(ValueError):
        Notifier().command('title', '', 0)


def test_command_replaces_the_stored_notification():
    notifier = Notifier()
    notifier.notification_id = '42'
    command = notifier.command('title', 'body', 3000)
    assert command[command.index('-r') + 1] == '42'
    assert command[-3:] == ['--', 'title', 'body']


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
