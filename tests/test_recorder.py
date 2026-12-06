import pytest

from mustamli.recorder import Recorder


def fake_arecord(tmp_path, monkeypatch, script):
    path = tmp_path / 'arecord'
    path.write_text(f'#!/bin/sh\n{script}\n')
    path.chmod(0o755)
    monkeypatch.setenv('PATH', f'{tmp_path}:/usr/bin:/bin')


def test_start_reports_arecord_failure(tmp_path, monkeypatch):
    fake_arecord(tmp_path, monkeypatch, "echo 'audio open error' >&2; exit 1")
    recorder = Recorder(310)
    with pytest.raises(RuntimeError, match='audio open error'):
        recorder.start(tmp_path / 'out.wav')
    assert not recorder.is_running()


def test_failed_start_deletes_partial_audio(tmp_path, monkeypatch):
    fake_arecord(tmp_path, monkeypatch, 'for last; do :; done; echo RIFF > "$last"; exit 1')
    path = tmp_path / 'out.wav'
    with pytest.raises(RuntimeError):
        Recorder(310).start(path)
    assert not path.exists()


def test_duration_limit_is_passed_to_arecord(tmp_path, monkeypatch):
    log = tmp_path / 'args'
    fake_arecord(tmp_path, monkeypatch, f'echo "$@" > {log}; exec sleep 30')
    recorder = Recorder(310)
    recorder.start(tmp_path / 'out.wav')
    recorder.stop()
    assert '-d 310 ' in log.read_text()


def test_start_reports_exit_code_without_stderr(tmp_path, monkeypatch):
    fake_arecord(tmp_path, monkeypatch, 'exit 3')
    with pytest.raises(RuntimeError, match='code 3'):
        Recorder(310).start(tmp_path / 'out.wav')


def test_stop_ends_a_running_recording(tmp_path, monkeypatch):
    fake_arecord(tmp_path, monkeypatch, 'exec sleep 30')
    recorder = Recorder(310)
    recorder.start(tmp_path / 'out.wav')
    assert recorder.is_running()
    recorder.stop()
    assert not recorder.is_running()
    assert recorder.stop() == ''
