import array
import logging
import math
import subprocess
import threading
import wave

RATE = 16000
TONES = {'start': 880, 'stop': 660}
AMPLITUDE = 8000
PLAY_TIMEOUT = 2
logger = logging.getLogger(__name__)


def tone_samples(frequency):
    # PipeWire wakes a suspended speaker slowly and swallows the first part of a sound; the silence absorbs it.
    silence = [0] * int(RATE * 0.1)
    length = int(RATE * 0.18)
    fade = int(RATE * 0.01)
    tone = []
    for index in range(length):
        envelope = min(1, index / fade, (length - 1 - index) / fade)
        tone.append(round(AMPLITUDE * envelope * math.sin(2 * math.pi * frequency * index / RATE)))
    return array.array('h', silence + tone)


def write_tones(directory):
    # Written even when sounds are off, so a full or read-only disk must not stop the daemon.
    try:
        for name, frequency in TONES.items():
            # Opened first: on Python 3.12 and 3.13 a wave.open() that fails leaves a broken object behind.
            with open(directory / f'{name}.wav', 'wb') as raw, wave.open(raw, 'wb') as file:
                file.setnchannels(1)
                file.setsampwidth(2)
                file.setframerate(RATE)
                file.writeframes(tone_samples(frequency).tobytes())
    except OSError as error:
        logger.warning('could not write the tones: %s', error)


def play(directory, name, wait=True):
    path = directory / f'{name}.wav'
    # A missing or stuck speaker must never stop the dictation itself.
    try:
        process = subprocess.Popen(
            ['aplay', '-q', str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
        )
    except OSError as error:
        logger.warning('could not play %s: %s', path.name, error)
        return
    if wait:
        finish(process, path.name)
    else:
        # Reaped on a thread, so the caller goes on at once and no zombie process is left.
        threading.Thread(target=finish, args=(process, path.name), daemon=True).start()


def finish(process, name):
    try:
        _, error = process.communicate(timeout=PLAY_TIMEOUT)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        logger.warning('could not play %s: timed out', name)
        return
    if process.returncode:
        logger.warning('could not play %s: %s', name, error.decode(errors='replace').strip())
