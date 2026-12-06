import subprocess
import time


class Recorder:
    def __init__(self, max_seconds):
        # arecord's own limit also ends the recording if the daemon is killed with SIGKILL.
        self.max_seconds = max_seconds
        self.process = None

    def start(self, path):
        self.process = subprocess.Popen(
            [
                'arecord',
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
                str(self.max_seconds),
                str(path),
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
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
        return error.decode(errors='replace').strip()

    def is_running(self):
        return self.process is not None and self.process.poll() is None
