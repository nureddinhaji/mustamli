import os
import socket
import tempfile
import threading
from types import SimpleNamespace

import pytest

from mustamli import daemon, notify
from mustamli.config import Config, ConfigError
from mustamli.daemon import Daemon, acquire_lock


class FakeRecorder:
    def __init__(self, start_error=None):
        self.start_error = start_error
        self.running = False
        self.stop_message = ''
        self.started_with = []
        self.microphones = []

    @staticmethod
    def resolve_microphone(microphone):
        if microphone == 'missing':
            raise RuntimeError('microphone "missing" not found; run: mustamli devices')
        return f'{microphone}.2' if microphone else ''

    def start(self, path, max_seconds, microphone=''):
        self.started_with.append(max_seconds)
        self.microphones.append(microphone)
        if self.start_error:
            raise self.start_error
        path.write_bytes(b'RIFF')
        self.running = True

    def stop(self):
        self.running = False
        return self.stop_message

    def is_running(self):
        return self.running


class FakeNotifier:
    def __init__(self):
        self.shown = []
        self.errors = []

    def show(self, title, body, timeout_ms=0):
        self.shown.append((title, body, timeout_ms))

    def error(self, error):
        self.errors.append(error)


class FakeModel:
    def __init__(self, text='', error=None):
        self.text = text
        self.error = error
        self.calls = []

    def transcribe(self, path, *, language=None):
        self.calls.append((path.exists(), language))
        if self.error:
            raise self.error
        return SimpleNamespace(text=self.text)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def make_daemon(tmp_path, model=None, recorder=None, load_config=Config, deliver=None, play_tone=None):
    pasted = []
    clock = Clock()
    instance = Daemon(
        model or FakeModel(),
        recorder or FakeRecorder(),
        FakeNotifier(),
        deliver or (lambda text, settings: pasted.append(text)),
        tmp_path / 'r.wav',
        clock,
        load_config,
        play_tone or (lambda name, wait=True: None),
    )
    return instance, pasted, clock


def titles(instance):
    return [title for title, _, _ in instance.notifier.shown]


def test_toggle_records_then_transcribes_and_pastes(tmp_path):
    model = FakeModel(text='  السلام عليكم ')
    instance, pasted, _ = make_daemon(tmp_path, model)
    assert instance.handle('toggle') == 'recording'
    assert instance.handle('status') == 'recording'
    assert instance.handle('toggle') == 'transcribing'
    assert model.calls == []
    instance.tick()
    assert model.calls == [(True, 'ar')]
    assert pasted == ['السلام عليكم']
    assert titles(instance) == [notify.RECORDING[0], notify.TRANSCRIBING[0], notify.DONE_TITLE]
    assert instance.notifier.shown[-1][1:] == ('السلام عليكم', 3000)
    assert not instance.recording_path.exists()
    assert instance.handle('status') == 'idle'


def test_empty_text_is_not_pasted(tmp_path):
    instance, pasted, _ = make_daemon(tmp_path, FakeModel(text='   '))
    instance.handle('toggle')
    instance.handle('toggle')
    instance.tick()
    assert pasted == []
    assert titles(instance)[-1] == notify.NOTHING_HEARD[0]


def test_undecodable_recording_counts_as_nothing_heard(tmp_path):
    instance, pasted, _ = make_daemon(tmp_path, FakeModel(error=ValueError('corrupt audio packet')))
    instance.handle('toggle')
    instance.handle('toggle')
    instance.tick()
    assert pasted == []
    assert titles(instance)[-1] == notify.NOTHING_HEARD[0]
    assert not instance.recording_path.exists()


def test_transcription_failure_is_reported_and_daemon_recovers(tmp_path):
    instance, _, _ = make_daemon(tmp_path, FakeModel(error=RuntimeError('boom')))
    instance.handle('toggle')
    instance.handle('toggle')
    instance.guarded(instance.tick)
    assert [str(error) for error in instance.notifier.errors] == ['boom']
    assert not instance.recording_path.exists()
    assert instance.handle('status') == 'idle'
    assert instance.handle('toggle') == 'recording'


def test_failed_start_replies_error_and_stays_idle(tmp_path):
    instance, _, _ = make_daemon(tmp_path, recorder=FakeRecorder(start_error=RuntimeError('no microphone')))
    assert instance.guarded(instance.handle, 'toggle') is None
    assert [str(error) for error in instance.notifier.errors] == ['no microphone']
    assert instance.handle('status') == 'idle'


def test_recorder_death_is_reported(tmp_path):
    recorder = FakeRecorder()
    instance, pasted, _ = make_daemon(tmp_path, recorder=recorder)
    instance.handle('toggle')
    recorder.running = False
    recorder.stop_message = 'device busy'
    instance.tick()
    assert [str(error) for error in instance.notifier.errors] == ['device busy']
    assert not instance.recording_path.exists()
    assert instance.handle('status') == 'idle'
    assert pasted == []


def test_recorder_death_without_message(tmp_path):
    recorder = FakeRecorder()
    instance, _, _ = make_daemon(tmp_path, recorder=recorder)
    instance.handle('toggle')
    recorder.running = False
    instance.tick()
    assert [str(error) for error in instance.notifier.errors] == ['arecord stopped']


def test_cancel_discards_the_recording(tmp_path):
    model = FakeModel(text='x')
    instance, pasted, _ = make_daemon(tmp_path, model)
    assert instance.handle('cancel') == 'idle'
    instance.handle('toggle')
    assert instance.handle('cancel') == 'cancelled'
    instance.tick()
    assert model.calls == []
    assert pasted == []
    assert not instance.recording_path.exists()
    assert titles(instance)[-1] == notify.CANCELLED[0]


def test_cancel_after_stop_request_skips_transcription(tmp_path):
    model = FakeModel(text='x')
    instance, pasted, _ = make_daemon(tmp_path, model)
    instance.handle('toggle')
    instance.handle('toggle')
    instance.handle('cancel')
    instance.tick()
    assert model.calls == []
    assert pasted == []


def test_auto_stop_after_max_recording(tmp_path):
    instance, pasted, clock = make_daemon(tmp_path, FakeModel(text='نص'))
    instance.handle('toggle')
    clock.now += Config().max_seconds - 1
    instance.tick()
    assert instance.handle('status') == 'recording'
    clock.now += 1
    instance.tick()
    assert instance.handle('status') == 'idle'
    assert titles(instance) == [notify.RECORDING[0], notify.AUTO_STOPPED[0], notify.DONE_TITLE]
    assert pasted == ['نص']


def test_stop_discards_without_notifying(tmp_path):
    instance, _, _ = make_daemon(tmp_path)
    instance.handle('toggle')
    shown = len(instance.notifier.shown)
    assert instance.handle('stop') == 'stopping'
    assert instance.stopping
    assert len(instance.notifier.shown) == shown
    assert not instance.recording_path.exists()


def test_unknown_command(tmp_path):
    instance, _, _ = make_daemon(tmp_path)
    assert instance.handle('dance') == 'unknown command'


@pytest.fixture
def short_dir():
    # A Unix socket path must fit in 107 bytes; pytest's tmp_path can be longer.
    with tempfile.TemporaryDirectory(prefix='mt') as path:
        yield path


def ask(path, payload):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(5)
        client.connect(path)
        client.sendall(payload)
        return client.makefile('r').readline().strip()


def test_serve_answers_commands_and_survives_bad_clients(tmp_path, short_dir):
    instance, _, _ = make_daemon(tmp_path)
    path = f'{short_dir}/s'
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(path)
        listener.listen()
        listener.settimeout(0.5)
        thread = threading.Thread(target=instance.serve, args=(listener,))
        thread.start()
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as silent:
                silent.connect(path)
                assert ask(path, b'\xff\xfe\n') == 'unknown command'
            assert ask(path, b'status\n') == 'idle'
            assert ask(path, b'stop\n') == 'stopping'
        finally:
            instance.stopping = True
            thread.join(timeout=5)
        assert not thread.is_alive()


def test_lock_is_exclusive(short_dir):
    first = acquire_lock(f'{short_dir}/lock')
    assert first is not None
    assert acquire_lock(f'{short_dir}/lock') is None
    os.close(first)
    second = acquire_lock(f'{short_dir}/lock')
    assert second is not None
    os.close(second)


def test_missing_model_notifies_and_exits(monkeypatch, short_dir):
    monkeypatch.setenv('XDG_RUNTIME_DIR', short_dir)

    def missing(*args, **kwargs):
        raise FileNotFoundError('ar: missing')

    shown = []
    monkeypatch.setattr(daemon, 'Model', missing)
    monkeypatch.setattr(daemon.Notifier, 'show', lambda self, *args: shown.append(args))
    monkeypatch.setattr(daemon.signal, 'signal', lambda *args: None)
    assert daemon.main() == daemon.MISSING_MODEL_EXIT
    assert shown == [notify.MISSING_MODEL]


def test_losing_the_lock_exits_before_loading_the_model(monkeypatch, short_dir):
    monkeypatch.setenv('XDG_RUNTIME_DIR', short_dir)

    def model(*args, **kwargs):
        raise AssertionError('the model must not load without the lock')

    monkeypatch.setattr(daemon, 'Model', model)
    monkeypatch.setattr(daemon, 'acquire_lock', lambda path: None)
    monkeypatch.setattr(daemon.signal, 'signal', lambda *args: None)
    assert daemon.main() == 0


def test_daemon_writes_the_tones_and_plays_them_from_its_folder(monkeypatch, short_dir):
    monkeypatch.setenv('XDG_RUNTIME_DIR', short_dir)
    played, created = [], {}

    class FakeDaemon:
        def __init__(self, *args, play_tone):
            created['play_tone'] = play_tone

        def serve(self, listener):
            created['play_tone']('start')

    monkeypatch.setattr(daemon, 'Model', lambda *args, **kwargs: None)
    monkeypatch.setattr(daemon, 'Daemon', FakeDaemon)
    monkeypatch.setattr(daemon.sounds, 'play', lambda *args, **kwargs: played.append(args))
    monkeypatch.setattr(daemon.signal, 'signal', lambda *args: None)
    assert daemon.main() == 0
    folder = daemon.runtime_dir()
    assert {path.name for path in folder.glob('*.wav')} == {'start.wav', 'stop.wav'}
    assert played == [(folder, 'start')]


def test_command_from_a_client_that_left_is_dropped(tmp_path, short_dir):
    instance, _, _ = make_daemon(tmp_path)
    path = f'{short_dir}/s'
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(path)
        listener.listen()
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.connect(path)
            client.sendall(b'toggle\n')
        connection, _ = listener.accept()
        instance.respond(connection)
    assert instance.handle('status') == 'idle'
    assert instance.recorder.running is False


def test_invalid_settings_refuse_to_record(tmp_path):
    def broken():
        raise ConfigError('config.toml: [recording] max_seconds must be from 10 to 1200')

    recorder = FakeRecorder()
    instance, _, _ = make_daemon(tmp_path, recorder=recorder, load_config=broken)
    assert instance.guarded(instance.handle, 'toggle') is None
    assert recorder.started_with == []
    assert [str(error) for error in instance.notifier.errors] == [
        'config.toml: [recording] max_seconds must be from 10 to 1200'
    ]
    assert instance.handle('status') == 'idle'


def test_settings_are_read_at_each_recording_start(tmp_path):
    settings = iter([Config(max_seconds=60), Config(max_seconds=20)])
    recorder = FakeRecorder()
    instance, pasted, clock = make_daemon(tmp_path, FakeModel(text='نص'), recorder, lambda: next(settings))
    instance.handle('toggle')
    clock.now += 60
    instance.tick()
    instance.handle('toggle')
    clock.now += 19
    instance.tick()
    assert instance.handle('status') == 'recording'
    clock.now += 1
    instance.tick()
    assert recorder.started_with == [60, 20]
    assert pasted == ['نص', 'نص']
    assert titles(instance).count(notify.AUTO_STOPPED[0]) == 2


class LoggingRecorder(FakeRecorder):
    def __init__(self, events):
        super().__init__()
        self.events = events

    def start(self, path, max_seconds, microphone=''):
        self.events.append('record')
        super().start(path, max_seconds, microphone)

    def stop(self):
        if self.running:
            self.events.append('stop recording')
        return super().stop()


class LoggingModel(FakeModel):
    def __init__(self, events):
        super().__init__(text='نص')
        self.events = events

    def transcribe(self, path, *, language=None):
        self.events.append('transcribe')
        return super().transcribe(path, language=language)


def sounding_daemon(tmp_path, sounds=True):
    events = []
    instance, _, clock = make_daemon(
        tmp_path,
        LoggingModel(events),
        LoggingRecorder(events),
        lambda: Config(sounds=sounds),
        play_tone=lambda name, wait=True: events.append(f'{name} tone' + ('' if wait else ', not waited')),
    )
    return instance, events, clock


def test_tones_frame_the_recording_and_stay_out_of_it(tmp_path):
    instance, events, _ = sounding_daemon(tmp_path)
    instance.handle('toggle')
    instance.handle('toggle')
    instance.tick()
    assert events == ['start tone', 'record', 'stop recording', 'stop tone, not waited', 'transcribe']


def test_auto_stop_plays_the_stop_tone_and_cancel_plays_none(tmp_path):
    instance, events, clock = sounding_daemon(tmp_path)
    instance.handle('toggle')
    clock.now += Config().max_seconds
    instance.tick()
    assert events[-2:] == ['stop tone, not waited', 'transcribe']
    instance.handle('toggle')
    instance.handle('cancel')
    assert events[-2:] == ['record', 'stop recording']


def test_stop_tone_follows_the_settings_the_recording_started_with(tmp_path):
    events = []
    settings = iter([Config(sounds=True), Config()])
    instance, _, _ = make_daemon(
        tmp_path,
        LoggingModel(events),
        LoggingRecorder(events),
        lambda: next(settings),
        play_tone=lambda name, wait=True: events.append(f'{name} tone' + ('' if wait else ', not waited')),
    )
    instance.handle('toggle')
    instance.handle('toggle')
    instance.tick()
    instance.handle('toggle')
    instance.handle('toggle')
    instance.tick()
    assert events.count('stop tone, not waited') == 1
    assert events[-3:] == ['record', 'stop recording', 'transcribe']


def test_recording_uses_the_current_name_of_the_microphone(tmp_path):
    settings = iter([Config(microphone='alsa_input.usb'), Config()])
    recorder = FakeRecorder()
    instance, _, _ = make_daemon(tmp_path, recorder=recorder, load_config=lambda: next(settings))
    instance.handle('toggle')
    instance.handle('cancel')
    instance.handle('toggle')
    assert recorder.microphones == ['alsa_input.usb.2', '']


def test_unknown_microphone_refuses_to_record_without_a_tone(tmp_path):
    events = []
    recorder = LoggingRecorder(events)
    instance, _, _ = make_daemon(
        tmp_path,
        recorder=recorder,
        load_config=lambda: Config(microphone='missing', sounds=True),
        play_tone=lambda name: events.append(f'{name} tone'),
    )
    assert instance.guarded(instance.handle, 'toggle') is None
    assert events == []
    assert [str(error) for error in instance.notifier.errors] == [
        'microphone "missing" not found; run: mustamli devices'
    ]
    assert instance.handle('status') == 'idle'


def test_no_tones_unless_turned_on(tmp_path):
    instance, events, _ = sounding_daemon(tmp_path, sounds=False)
    instance.handle('toggle')
    instance.handle('toggle')
    instance.tick()
    assert events == ['record', 'stop recording', 'transcribe']


def test_text_settings_are_applied_before_pasting(tmp_path):
    settings = Config(arabic_digits=True, replacements=(('سطر جديد', '\n'),))
    instance, pasted, _ = make_daemon(tmp_path, FakeModel(text='عندي 3 كتب سطر جديد'), load_config=lambda: settings)
    instance.handle('toggle')
    instance.handle('toggle')
    instance.tick()
    assert pasted == ['عندي ٣ كتب\n']
    assert instance.notifier.shown[-1][:2] == (notify.DONE_TITLE, 'عندي ٣ كتب\n')


def test_text_emptied_by_replacements_counts_as_nothing_heard(tmp_path):
    settings = Config(replacements=(('ممم', ''),))
    instance, pasted, _ = make_daemon(tmp_path, FakeModel(text='ممم'), load_config=lambda: settings)
    instance.handle('toggle')
    instance.handle('toggle')
    instance.tick()
    assert pasted == []
    assert titles(instance)[-1] == notify.NOTHING_HEARD[0]


def test_dictated_new_line_alone_is_pasted(tmp_path):
    settings = Config(replacements=(('سطر جديد', '\n'),))
    instance, pasted, _ = make_daemon(tmp_path, FakeModel(text='سطر جديد'), load_config=lambda: settings)
    instance.handle('toggle')
    instance.handle('toggle')
    instance.tick()
    assert pasted == ['\n']
    assert instance.notifier.shown[-1][:2] == (notify.DONE_TITLE, '↵')


def test_dictated_space_alone_is_pasted(tmp_path):
    settings = Config(replacements=(('مسافة', ' '),))
    instance, pasted, _ = make_daemon(tmp_path, FakeModel(text='مسافة'), load_config=lambda: settings)
    instance.handle('toggle')
    instance.handle('toggle')
    instance.tick()
    assert pasted == [' ']


def dictate(instance):
    instance.handle('toggle')
    instance.handle('toggle')
    instance.tick()


def test_last_before_any_text_is_empty(tmp_path):
    instance, pasted, _ = make_daemon(tmp_path)
    assert instance.handle('last') == 'empty'
    instance.tick()
    assert pasted == []


def test_last_pastes_the_same_text_after_replying(tmp_path):
    instance, pasted, _ = make_daemon(tmp_path, FakeModel(text='نص'))
    dictate(instance)
    assert instance.handle('last') == 'pasting'
    assert pasted == ['نص']
    instance.tick()
    assert pasted == ['نص', 'نص']
    assert instance.notifier.shown[-1] == (notify.DONE_TITLE, 'نص', 3000)
    instance.tick()
    assert pasted == ['نص', 'نص']


def test_last_while_recording_is_refused(tmp_path):
    instance, _, _ = make_daemon(tmp_path, FakeModel(text='نص'))
    dictate(instance)
    instance.handle('toggle')
    assert instance.handle('last') == 'recording'
    instance.handle('toggle')
    assert instance.handle('last') == 'recording'


def test_failed_last_is_reported_once(tmp_path):
    calls = []

    def failing(text, settings):
        calls.append(text)
        if len(calls) > 1:
            raise RuntimeError('xdotool failed')

    instance, _, _ = make_daemon(tmp_path, FakeModel(text='نص'), deliver=failing)
    dictate(instance)
    instance.handle('last')
    instance.guarded(instance.tick)
    instance.guarded(instance.tick)
    assert calls == ['نص', 'نص']
    assert [str(error) for error in instance.notifier.errors] == ['xdotool failed']


def test_text_survives_a_failed_paste_for_last(tmp_path):
    def failing(text, settings):
        raise RuntimeError('xdotool failed')

    instance, _, _ = make_daemon(tmp_path, FakeModel(text='نص'), deliver=failing)
    instance.handle('toggle')
    instance.handle('toggle')
    instance.guarded(instance.tick)
    assert instance.last_text == 'نص'
    assert instance.handle('last') == 'pasting'


def test_clipboard_mode_says_copied(tmp_path):
    delivered = []
    settings = Config(mode='clipboard')
    instance, _, _ = make_daemon(
        tmp_path,
        FakeModel(text='نص'),
        load_config=lambda: settings,
        deliver=lambda text, given: delivered.append((text, given)),
    )
    dictate(instance)
    assert delivered == [('نص', settings)]
    assert instance.notifier.shown[-1] == (notify.COPIED_TITLE, 'نص', 3000)
    assert instance.handle('last') == 'copying'
    instance.tick()
    assert delivered[-1] == ('نص', settings)
    assert instance.notifier.shown[-1][0] == notify.COPIED_TITLE


def test_last_reads_the_settings_again(tmp_path):
    settings = iter([Config(), Config(mode='clipboard')])
    delivered = []
    instance, _, _ = make_daemon(
        tmp_path,
        FakeModel(text='نص'),
        load_config=lambda: next(settings),
        deliver=lambda text, given: delivered.append(given.mode),
    )
    dictate(instance)
    instance.handle('last')
    instance.tick()
    assert delivered == ['paste', 'clipboard']


def test_last_with_broken_settings_replies_error(tmp_path):
    def broken():
        raise ConfigError('config.toml: bad')

    instance, pasted, _ = make_daemon(tmp_path, FakeModel(text='نص'))
    dictate(instance)
    instance.load_config = broken
    assert instance.guarded(instance.handle, 'last') is None
    instance.tick()
    assert pasted == ['نص']
    assert [str(error) for error in instance.notifier.errors] == ['config.toml: bad']
