import time
import wave

from mustamli import sounds


def test_tones_are_short_quiet_16khz_mono(tmp_path):
    sounds.write_tones(tmp_path)
    for name in sounds.TONES:
        with wave.open(str(tmp_path / f'{name}.wav'), 'rb') as file:
            assert (file.getnchannels(), file.getsampwidth(), file.getframerate()) == (1, 2, 16000)
            assert 0.25 < file.getnframes() / 16000 < 0.3
    samples = sounds.tone_samples(880)
    assert set(samples[: int(16000 * 0.1)]) == {0}
    assert 0 < max(samples) <= sounds.AMPLITUDE
    assert abs(samples[-1]) < 0.01 * sounds.AMPLITUDE


def test_unwritable_folder_is_only_logged(tmp_path, caplog):
    sounds.write_tones(tmp_path / 'missing')
    assert caplog.records[0].getMessage().startswith('could not write the tones: [Errno 2]')


def fake_aplay(tmp_path, monkeypatch, script):
    path = tmp_path / 'bin' / 'aplay'
    path.parent.mkdir()
    path.write_text(f'#!/bin/sh\n{script}\n')
    path.chmod(0o755)
    monkeypatch.setenv('PATH', f'{path.parent}:/usr/bin:/bin')


def test_play_runs_aplay_on_the_named_tone(tmp_path, monkeypatch):
    log = tmp_path / 'args'
    fake_aplay(tmp_path, monkeypatch, f'echo "$@" > {log}')
    sounds.play(tmp_path, 'start')
    assert log.read_text() == f'-q {tmp_path}/start.wav\n'


def test_play_failures_are_only_logged(tmp_path, monkeypatch, caplog):
    fake_aplay(tmp_path, monkeypatch, "echo 'no such device' >&2; exit 1")
    sounds.play(tmp_path, 'stop')
    monkeypatch.setenv('PATH', str(tmp_path / 'empty'))
    sounds.play(tmp_path, 'stop')
    messages = [record.getMessage() for record in caplog.records]
    assert messages[0] == 'could not play stop.wav: no such device'
    assert messages[1].startswith('could not play stop.wav: [Errno 2]')


def test_stuck_player_is_given_up(tmp_path, monkeypatch, caplog):
    fake_aplay(tmp_path, monkeypatch, 'exec sleep 30')
    monkeypatch.setattr(sounds, 'PLAY_TIMEOUT', 0.1)
    sounds.play(tmp_path, 'start')
    assert caplog.records[0].getMessage() == 'could not play start.wav: timed out'


def test_unwaited_tone_returns_at_once(tmp_path, monkeypatch):
    log = tmp_path / 'done'
    fake_aplay(tmp_path, monkeypatch, f'sleep 0.5; echo done > {log}')
    started = time.monotonic()
    sounds.play(tmp_path, 'stop', wait=False)
    assert time.monotonic() - started < 0.3
    assert not log.exists()
    for _ in range(50):
        if log.exists():
            break
        time.sleep(0.05)
    assert log.read_text() == 'done\n'
