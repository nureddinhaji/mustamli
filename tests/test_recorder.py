import json
import struct
import subprocess
import wave

import pytest

from mustamli.recorder import Recorder, repair_wav_header, sources


def fake_arecord(tmp_path, monkeypatch, script):
    path = tmp_path / 'arecord'
    path.write_text(f'#!/bin/sh\n{script}\n')
    path.chmod(0o755)
    monkeypatch.setenv('PATH', f'{tmp_path}:/usr/bin:/bin')


def test_start_reports_arecord_failure(tmp_path, monkeypatch):
    fake_arecord(tmp_path, monkeypatch, "echo 'audio open error' >&2; exit 1")
    recorder = Recorder()
    with pytest.raises(RuntimeError, match='audio open error'):
        recorder.start(tmp_path / 'out.wav', 300)
    assert not recorder.is_running()


def test_failed_start_deletes_partial_audio(tmp_path, monkeypatch):
    fake_arecord(tmp_path, monkeypatch, 'for last; do :; done; echo RIFF > "$last"; exit 1')
    path = tmp_path / 'out.wav'
    with pytest.raises(RuntimeError):
        Recorder().start(path, 300)
    assert not path.exists()


def test_duration_limit_is_passed_to_arecord(tmp_path, monkeypatch):
    log = tmp_path / 'args'
    fake_arecord(tmp_path, monkeypatch, f'echo "$@" > {log}; exec sleep 30')
    recorder = Recorder()
    recorder.start(tmp_path / 'out.wav', 1200)
    recorder.stop()
    assert '-d 1210 ' in log.read_text()


def test_start_reports_exit_code_without_stderr(tmp_path, monkeypatch):
    fake_arecord(tmp_path, monkeypatch, 'exit 3')
    with pytest.raises(RuntimeError, match='code 3'):
        Recorder().start(tmp_path / 'out.wav', 300)


def test_stop_ends_a_running_recording(tmp_path, monkeypatch):
    fake_arecord(tmp_path, monkeypatch, 'exec sleep 30')
    recorder = Recorder()
    recorder.start(tmp_path / 'out.wav', 300)
    assert recorder.is_running()
    recorder.stop()
    assert not recorder.is_running()
    assert recorder.stop() == ''


def write_wav(path, frames, claimed_frames):
    header = bytearray(44)
    header[0:4], header[8:16], header[36:40] = b'RIFF', b'WAVEfmt ', b'data'
    header[16:36] = struct.pack('<IHHIIHH', 16, 1, 1, 16000, 32000, 2, 16)
    header[4:8] = struct.pack('<I', 36 + claimed_frames * 2)
    header[40:44] = struct.pack('<I', claimed_frames * 2)
    path.write_bytes(bytes(header) + b'\1\0' * frames)


def test_stop_repairs_a_header_that_claims_too_much(tmp_path, monkeypatch):
    path = tmp_path / 'out.wav'
    fake_arecord(tmp_path, monkeypatch, 'exec sleep 30')
    recorder = Recorder()
    recorder.start(path, 300)
    # Like arecord on the pulse device: the header still says 20 s when it is stopped after 3.
    write_wav(path, 48000, 320000)
    recorder.stop()
    with wave.open(str(path)) as audio:
        assert audio.getnframes() == 48000
    assert struct.unpack('<I', path.read_bytes()[4:8])[0] == path.stat().st_size - 8


def test_repair_leaves_a_header_that_claims_less_alone(tmp_path):
    path = tmp_path / 'out.wav'
    write_wav(path, 100, 60)
    before = path.read_bytes()
    repair_wav_header(path)
    assert path.read_bytes() == before


def test_repair_leaves_a_correct_header_alone(tmp_path):
    path = tmp_path / 'out.wav'
    write_wav(path, 100, 100)
    before = path.read_bytes()
    repair_wav_header(path)
    assert path.read_bytes() == before


@pytest.mark.parametrize('content', [b'', b'RIFF', b'not a wav file at all, but long enough to hold a header'])
def test_repair_ignores_files_that_are_not_wav(tmp_path, content):
    path = tmp_path / 'out.wav'
    path.write_bytes(content)
    repair_wav_header(path)
    assert path.read_bytes() == content


def test_repair_tolerates_a_missing_file(tmp_path):
    repair_wav_header(tmp_path / 'missing.wav')


def test_microphone_records_through_the_pulse_device(tmp_path, monkeypatch):
    log = tmp_path / 'args'
    fake_arecord(tmp_path, monkeypatch, f'echo "$PULSE_SOURCE|$@" > {log}; exec sleep 30')
    recorder = Recorder()
    recorder.start(tmp_path / 'out.wav', 300, 'alsa_input.usb-mic')
    recorder.stop()
    assert log.read_text().startswith('alsa_input.usb-mic|-D pulse -F 20000 -q ')


def test_default_microphone_leaves_the_device_alone(tmp_path, monkeypatch):
    log = tmp_path / 'args'
    monkeypatch.setenv('PULSE_SOURCE', 'inherited')
    fake_arecord(tmp_path, monkeypatch, f'echo "$PULSE_SOURCE|$@" > {log}; exec sleep 30')
    recorder = Recorder()
    recorder.start(tmp_path / 'out.wav', 300)
    recorder.stop()
    assert log.read_text().startswith('inherited|-q ')


SOURCES = [
    {
        'name': 'alsa_output.pci-0000_00_1f.3.analog-stereo.monitor',
        'description': 'Monitor of Built-in Audio Analog Stereo',
        'monitor_source': 'alsa_output.pci-0000_00_1f.3.analog-stereo',
        'properties': {'device.class': 'monitor'},
    },
    {
        'name': 'alsa_input.pci-0000_00_1f.3.analog-stereo.7',
        'description': 'Built-in Audio Analog Stereo',
        'monitor_source': '',
        'properties': {'device.class': 'sound', 'node.nick': 'ALC897 Analog'},
    },
    {
        'name': 'alsa_input.usb-Blue_Yeti-00.mono-fallback',
        'description': 'Yeti Stereo Microphone Mono',
        'monitor_source': '',
        'properties': {'device.class': 'sound'},
    },
]


def fake_pactl(tmp_path, monkeypatch, sources=SOURCES, script=None):
    (tmp_path / 'sources.json').write_text(json.dumps(sources))
    path = tmp_path / 'pactl'
    path.write_text(f'#!/bin/sh\n{script or f"echo $@ >> {tmp_path}/pactl.log; cat {tmp_path}/sources.json"}\n')
    path.chmod(0o755)
    monkeypatch.setenv('PATH', f'{tmp_path}:/usr/bin:/bin')


def test_pactl_runs_with_c_number_format(tmp_path, monkeypatch):
    fake_pactl(tmp_path, monkeypatch, script=f'echo "$LC_ALL" > {tmp_path}/locale; cat {tmp_path}/sources.json')
    monkeypatch.setenv('LC_ALL', 'tr_TR.UTF-8')
    sources()
    assert (tmp_path / 'locale').read_text() == 'C\n'


def test_sources_lists_microphones_without_monitors(tmp_path, monkeypatch):
    fake_pactl(tmp_path, monkeypatch)
    assert sources() == [
        ('alsa_input.pci-0000_00_1f.3.analog-stereo.7', 'Built-in Audio Analog Stereo'),
        ('alsa_input.usb-Blue_Yeti-00.mono-fallback', 'Yeti Stereo Microphone Mono'),
    ]
    assert (tmp_path / 'pactl.log').read_text() == '-f json list sources\n'


def test_sources_tolerates_missing_details(tmp_path, monkeypatch):
    fake_pactl(tmp_path, monkeypatch, [{'name': 'a', 'description': None}, {'name': 'b', 'properties': {}}])
    assert sources() == [('a', ''), ('b', '')]


@pytest.mark.parametrize(
    'output',
    ['not json', '[{"description": "no name"}]', '{"name": "a dict"}', '[{"name": "a", "properties": []}]'],
)
def test_unreadable_pactl_output_is_a_clear_error(tmp_path, monkeypatch, output):
    (tmp_path / 'output').write_text(output)
    fake_pactl(tmp_path, monkeypatch, script=f'cat {tmp_path}/output')
    with pytest.raises(RuntimeError, match='^could not read the list of microphones from pactl$'):
        sources()


def test_non_utf8_names_do_not_stop_the_listing(tmp_path, monkeypatch):
    (tmp_path / 'output').write_bytes(b'[{"name": "mic-\xff"}]')
    fake_pactl(tmp_path, monkeypatch, script=f'cat {tmp_path}/output')
    assert sources() == [('mic-\ufffd', '')]


def test_sources_reports_a_pactl_failure(tmp_path, monkeypatch):
    fake_pactl(tmp_path, monkeypatch, script="echo 'Connection failure: Connection refused' >&2; exit 1")
    with pytest.raises(RuntimeError, match='pactl failed: Connection failure: Connection refused$'):
        sources()


def test_sources_gives_up_on_a_stuck_pactl(monkeypatch):
    def timed_out(args, **kwargs):
        raise subprocess.TimeoutExpired(args, kwargs['timeout'])

    monkeypatch.setattr(subprocess, 'run', timed_out)
    with pytest.raises(RuntimeError, match='pactl did not answer'):
        sources()


def test_missing_pactl_names_the_package(tmp_path, monkeypatch):
    monkeypatch.setenv('PATH', str(tmp_path))
    with pytest.raises(RuntimeError, match=r'needs pactl \(package pulseaudio-utils\)'):
        sources()


def test_default_microphone_does_not_ask_pactl(tmp_path, monkeypatch):
    monkeypatch.setenv('PATH', str(tmp_path))
    assert Recorder.resolve_microphone('') == ''


@pytest.mark.parametrize(
    'saved',
    [
        'alsa_input.pci-0000_00_1f.3.analog-stereo.7',
        'alsa_input.pci-0000_00_1f.3.analog-stereo.2',
        'alsa_input.pci-0000_00_1f.3.analog-stereo',
    ],
)
def test_microphone_is_found_when_only_its_number_changed(tmp_path, monkeypatch, saved):
    fake_pactl(tmp_path, monkeypatch)
    assert Recorder.resolve_microphone(saved) == 'alsa_input.pci-0000_00_1f.3.analog-stereo.7'


def test_exact_name_wins_over_a_numbered_twin(tmp_path, monkeypatch):
    twins = [{**SOURCES[1], 'name': f'alsa_input.pci-0000_00_1f.3.analog-stereo.{n}'} for n in (2, 3)]
    fake_pactl(tmp_path, monkeypatch, twins)
    assert Recorder.resolve_microphone('alsa_input.pci-0000_00_1f.3.analog-stereo.3').endswith('.3')


@pytest.mark.parametrize(
    'saved',
    [
        'alsa_input.usb-Other_Mic-00.mono-fallback',
        'alsa_output.pci-0000_00_1f.3.analog-stereo.monitor',
        'alsa_input.pci-0000_00_1f.3.analog',
        'alsa_input.pci-0000_00_1f.analog-stereo.7',
    ],
)
def test_unknown_microphone_is_refused(tmp_path, monkeypatch, saved):
    fake_pactl(tmp_path, monkeypatch)
    with pytest.raises(RuntimeError, match=f'microphone "{saved}" not found; run: mustamli devices'):
        Recorder.resolve_microphone(saved)


def test_two_numbered_twins_are_refused(tmp_path, monkeypatch):
    twins = [{**SOURCES[1], 'name': f'alsa_input.pci-0000_00_1f.3.analog-stereo.{n}'} for n in (2, 3)]
    fake_pactl(tmp_path, monkeypatch, twins)
    with pytest.raises(RuntimeError, match='not found'):
        Recorder.resolve_microphone('alsa_input.pci-0000_00_1f.3.analog-stereo.7')
