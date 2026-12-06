import socket
import subprocess
import sys
import tempfile
import threading

import pytest

from mustamli import cli, notify


@pytest.fixture
def runtime(monkeypatch):
    # A Unix socket path must fit in 107 bytes; pytest's tmp_path can be longer.
    with tempfile.TemporaryDirectory(prefix='mt') as path:
        monkeypatch.setenv('XDG_RUNTIME_DIR', path)
        yield cli.runtime_dir()


def test_send_without_a_daemon(runtime):
    assert cli.send('status') is None


def test_send_with_a_stale_socket(runtime):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stale:
        stale.bind(str(runtime / 'daemon.sock'))
    assert cli.send('status') is None


def test_send_rejects_an_empty_reply(runtime):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(runtime / 'daemon.sock'))
        listener.listen()

        def hang_up():
            connection, _ = listener.accept()
            connection.close()

        thread = threading.Thread(target=hang_up)
        thread.start()
        with pytest.raises(ConnectionError):
            cli.send('status')
        thread.join(timeout=5)


def test_send_returns_the_reply(runtime):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(runtime / 'daemon.sock'))
        listener.listen()
        received = []

        def answer():
            connection, _ = listener.accept()
            with connection:
                received.append(connection.makefile('rb').readline())
                connection.sendall(b'idle\n')

        thread = threading.Thread(target=answer)
        thread.start()
        assert cli.send('status') == 'idle'
        thread.join(timeout=5)
        assert received == [b'status\n']


class FakeProcess:
    def __init__(self, code=None):
        self.code = code

    def poll(self):
        return self.code


class Clock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = 0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps += 1
        self.now += seconds


def run_toggle(monkeypatch, replies, process):
    replies = iter(replies)
    monkeypatch.setattr(cli, 'send', lambda command: next(replies))
    spawned = []
    clock = Clock()

    def spawn():
        spawned.append(True)
        return process

    code = cli.toggle(spawn, clock, clock.sleep)
    return code, spawned, clock


def test_toggle_with_a_running_daemon_does_not_spawn(monkeypatch, runtime):
    code, spawned, _ = run_toggle(monkeypatch, ['recording'], FakeProcess())
    assert (code, spawned) == (0, [])


def test_toggle_spawns_the_daemon_once(monkeypatch, runtime):
    code, spawned, _ = run_toggle(monkeypatch, [None, None, None, 'recording'], FakeProcess())
    assert (code, spawned) == (0, [True])


def test_toggle_stops_and_notifies_when_the_daemon_fails(monkeypatch, runtime):
    shown = []
    monkeypatch.setattr(cli.Notifier, 'show', lambda self, *args: shown.append(args))
    code, _, clock = run_toggle(monkeypatch, [None] * 200, FakeProcess(code=1))
    assert code == 1
    assert clock.sleeps == 0
    assert shown[0][0] == notify.NOT_STARTED_TITLE


def test_missing_model_is_not_notified_twice(monkeypatch, runtime):
    shown = []
    monkeypatch.setattr(cli.Notifier, 'show', lambda self, *args: shown.append(args))
    code, _, _ = run_toggle(monkeypatch, [None] * 200, FakeProcess(code=cli.MISSING_MODEL_EXIT))
    assert code == 1
    assert shown == []


def test_missing_model_exit_codes_match():
    from mustamli import daemon

    assert cli.MISSING_MODEL_EXIT == daemon.MISSING_MODEL_EXIT


def test_toggle_keeps_waiting_when_another_daemon_won(monkeypatch, runtime):
    code, _, _ = run_toggle(monkeypatch, [None, None, None, 'recording'], FakeProcess(code=0))
    assert code == 0


def test_toggle_gives_up_after_the_deadline(monkeypatch, runtime):
    shown = []
    monkeypatch.setattr(cli.Notifier, 'show', lambda self, *args: shown.append(args))
    code, _, clock = run_toggle(monkeypatch, [None] * 1000, FakeProcess())
    assert code == 1
    assert clock.now >= cli.START_TIMEOUT
    assert shown[0][0] == notify.NOT_STARTED_TITLE


def test_toggle_reports_a_failed_command(monkeypatch, runtime):
    code, _, _ = run_toggle(monkeypatch, ['error'], FakeProcess())
    assert code == 1


def test_start_asks_the_daemon_for_its_status(monkeypatch, runtime, capsys):
    asked = []
    monkeypatch.setattr(cli, 'send_or_spawn', lambda command: asked.append(command) or 0)
    assert cli.main(['start']) == 0
    assert asked == ['status']


def test_spawned_daemon_is_probed_with_the_command_itself(monkeypatch, runtime):
    sent = []
    replies = iter([None, None, 'idle'])
    monkeypatch.setattr(cli, 'send', lambda command: sent.append(command) or next(replies))
    spawned = []
    clock = Clock()
    code = cli.send_or_spawn('status', lambda: spawned.append(True) or FakeProcess(), clock, clock.sleep)
    assert (code, sent, spawned) == (0, ['status', 'status', 'status'], [True])


def test_autostart_command_turns_it_on_and_off(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setattr(cli.sys, 'executable', '/usr/bin/python3')
    for argv in ([], ['on'], [], ['off'], []):
        assert cli.main(['autostart', *argv]) == 0
    assert capsys.readouterr().out == 'off\non\non\noff\noff\n'
    assert not (tmp_path / 'autostart' / 'mustamli.desktop').exists()


def test_autostart_on_reports_an_unsafe_path(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    monkeypatch.setattr(cli.sys, 'executable', '/home/my user/python')
    assert cli.main(['autostart', 'on']) == 1
    assert 'spaces or symbols' in capsys.readouterr().err


def test_control_reports_a_failed_command(monkeypatch, runtime):
    monkeypatch.setattr(cli, 'send', lambda command: 'error')
    assert cli.main(['cancel']) == 1


def test_last_is_sent_to_the_daemon(monkeypatch, runtime, capsys):
    sent = []
    monkeypatch.setattr(cli, 'send', lambda command: sent.append(command) or 'pasting')
    assert cli.main(['last']) == 0
    assert sent == ['last']
    assert capsys.readouterr().out == 'pasting\n'


def test_devices_lists_names_in_a_column(monkeypatch, capsys):
    listed = [('alsa_input.usb-mic', 'USB Microphone'), ('alsa_input.pci.analog-stereo.7', 'Built-in Audio')]
    monkeypatch.setattr('mustamli.recorder.sources', lambda: listed)
    assert cli.main(['devices']) == 0
    assert capsys.readouterr().out == (
        'alsa_input.usb-mic              USB Microphone\nalsa_input.pci.analog-stereo.7  Built-in Audio\n'
    )


def test_devices_reports_a_missing_pactl(monkeypatch, capsys):
    def missing():
        raise RuntimeError('choosing a microphone needs pactl (package pulseaudio-utils)')

    monkeypatch.setattr('mustamli.recorder.sources', missing)
    assert cli.main(['devices']) == 1
    assert capsys.readouterr().err == 'mustamli: choosing a microphone needs pactl (package pulseaudio-utils)\n'


def test_devices_reports_no_microphones(monkeypatch, capsys):
    monkeypatch.setattr('mustamli.recorder.sources', list)
    assert cli.main(['devices']) == 1
    assert capsys.readouterr().err == 'mustamli: no microphones found\n'


def test_control_without_a_daemon(runtime, capsys):
    assert cli.main(['status']) == 0
    assert capsys.readouterr().out == 'not running\n'


def test_daemon_command_is_hidden_from_help(capsys):
    with pytest.raises(SystemExit):
        cli.main(['--help'])
    listed = [line.split()[0] for line in capsys.readouterr().out.splitlines() if line.startswith('    ')]
    assert 'toggle' in listed
    assert 'daemon' not in listed


def test_shortcut_path_does_not_load_tinyasr_or_the_settings(runtime):
    code = 'import sys, mustamli.cli as c; c.main(["status"]); print({"tinyasr", "tomllib"} & set(sys.modules))'
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True)
    assert result.stdout.splitlines()[-1] == 'set()'


def test_config_creates_the_template_then_checks_it(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    path = tmp_path / 'mustamli' / 'config.toml'
    assert cli.main(['config']) == 0
    assert capsys.readouterr().out == f'Created {path}\nvalid\n'
    assert path.exists()
    assert cli.main(['config']) == 0
    assert capsys.readouterr().out == f'{path}\nvalid\n'


def test_config_reports_an_invalid_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path))
    path = tmp_path / 'mustamli' / 'config.toml'
    path.parent.mkdir()
    path.write_text('[recording]\nmax_seconds = 5\n')
    assert cli.main(['config']) == 1
    output = capsys.readouterr()
    assert output.out == f'{path}\n'
    assert output.err.startswith('mustamli: config.toml: ')
    assert 'max_seconds must be from 10 to 1200' in output.err
