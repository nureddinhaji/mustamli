import json
import logging
import os
import re
import subprocess
import time

logger = logging.getLogger(__name__)


def sources():
    try:
        result = subprocess.run(
            ['pactl', '-f', 'json', 'list', 'sources'],
            capture_output=True,
            text=True,
            errors='replace',
            timeout=2,
            check=False,
            # pactl 15.99.1 (Ubuntu 22.04) writes decimals in the user's locale, which breaks its JSON.
            env={**os.environ, 'LC_ALL': 'C'},
        )
    except FileNotFoundError:
        raise RuntimeError('choosing a microphone needs pactl (package pulseaudio-utils)') from None
    except subprocess.TimeoutExpired:
        raise RuntimeError('pactl did not answer; is the sound server running?') from None
    if result.returncode:
        raise RuntimeError(f'pactl failed: {result.stderr.strip()}')
    try:
        # A monitor records what the speakers play, not a microphone.
        return [
            (source['name'], source.get('description') or '')
            for source in json.loads(result.stdout)
            if source.get('properties', {}).get('device.class') != 'monitor'
        ]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise RuntimeError('could not read the list of microphones from pactl') from None


def without_suffix(name):
    # WirePlumber 0.4 appends .N to de-duplicate node names, and N can change after a restart.
    return re.sub(r'\.\d+$', '', name)


WAV_HEADER_SIZE = 44


def repair_wav_header(path):
    # arecord on the pulse device exits on EINTR without writing the final sizes, so the header keeps the -d length.
    try:
        with path.open('r+b') as file:
            header = file.read(WAV_HEADER_SIZE)
            size = file.seek(0, os.SEEK_END)
            if len(header) < WAV_HEADER_SIZE or header[:4] != b'RIFF' or header[36:40] != b'data':
                return
            data_size = (size - WAV_HEADER_SIZE) // 2 * 2
            if int.from_bytes(header[40:44], 'little') <= data_size:
                return
            file.seek(4)
            file.write((data_size + WAV_HEADER_SIZE - 8).to_bytes(4, 'little'))
            file.seek(40)
            file.write(data_size.to_bytes(4, 'little'))
    except OSError as error:
        logger.warning('could not repair the recording header: %s', error)


class Recorder:
    def __init__(self):
        self.process = None
        self.path = None

    @staticmethod
    def resolve_microphone(microphone):
        if not microphone:
            return ''
        names = [name for name, _ in sources()]
        if microphone in names:
            return microphone
        matches = [name for name in names if without_suffix(name) == without_suffix(microphone)]
        # Without this check a wrong name would record from the default microphone with no sign of it.
        if len(matches) != 1:
            raise RuntimeError(f'microphone "{microphone}" not found; run: mustamli devices')
        logger.info('microphone %s is now named %s', microphone, matches[0])
        return matches[0]

    def start(self, path, max_seconds, microphone=''):
        # Only the pulse device honors PULSE_SOURCE; its 20 ms period keeps the last word, as a stop drops a period.
        device = ['-D', 'pulse', '-F', '20000'] if microphone else []
        environment = {**os.environ, 'PULSE_SOURCE': microphone} if microphone else None
        self.path = path
        # arecord's own limit, a little past the daemon's, also ends the recording if the daemon is killed with SIGKILL.
        self.process = subprocess.Popen(
            [
                'arecord',
                *device,
                '-q',
                '-f',
                'S16_LE',
                '-r',
                '16000',
                '-c',
                '1',
                '-t',
                'wav',
                '-d',
                str(max_seconds + 10),
                str(path),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            env=environment,
        )
        time.sleep(0.2)
        if not self.is_running():
            code = self.process.returncode
            error = self.stop()
            path.unlink(missing_ok=True)
            raise RuntimeError(error or f'arecord exited with code {code}')

    def stop(self):
        process, self.process = self.process, None
        if process is None:
            return ''
        if process.poll() is None:
            process.terminate()
        try:
            _, error = process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            _, error = process.communicate()
        repair_wav_header(self.path)
        return error.decode(errors='replace').strip()

    def is_running(self):
        return self.process is not None and self.process.poll() is None
