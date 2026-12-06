import contextlib
import fcntl
import functools
import logging
import os
import signal
import socket
import sys
import time

from tinyasr import Model

from . import config, notify, sounds
from .notify import Notifier
from .output import deliver
from .paths import runtime_dir
from .recorder import Recorder
from .text import process

MISSING_MODEL_EXIT = 2
logger = logging.getLogger(__name__)


class Daemon:
    def __init__(
        self,
        model,
        recorder,
        notifier,
        deliver,
        recording_path,
        clock=time.monotonic,
        load_config=config.load,
        play_tone=lambda name, wait=True: None,
    ):
        self.model = model
        self.recorder = recorder
        self.notifier = notifier
        self.deliver = deliver
        self.recording_path = recording_path
        self.clock = clock
        self.load_config = load_config
        self.play_tone = play_tone
        self.settings = config.Config()
        self.recording = False
        self.started_at = 0.0
        self.finish_requested = False
        self.stopping = False
        # Kept in memory only, so the dictated text never reaches the disk.
        self.last_text = ''
        self.redeliver_settings = None

    def handle(self, command):
        if command == 'toggle':
            if self.recording:
                self.finish_requested = True
                return 'transcribing'
            settings = self.load_config()
            microphone = self.recorder.resolve_microphone(settings.microphone)
            # Played before arecord starts, so the tone never ends up in the recording.
            if settings.sounds:
                self.play_tone('start')
            self.recorder.start(self.recording_path, settings.max_seconds, microphone)
            self.settings = settings
            self.recording = True
            self.started_at = self.clock()
            self.notifier.show(*notify.RECORDING)
            return 'recording'
        if command == 'cancel':
            if not self.recording:
                return 'idle'
            self.discard()
            self.notifier.show(*notify.CANCELLED)
            return 'cancelled'
        if command == 'last':
            if self.recording:
                return 'recording'
            if not self.last_text:
                return 'empty'
            # Read here, so a broken settings file is reported to the command instead of only in a notification.
            self.redeliver_settings = self.load_config()
            return 'copying' if self.redeliver_settings.mode == 'clipboard' else 'pasting'
        if command == 'status':
            return 'recording' if self.recording else 'idle'
        if command == 'stop':
            if self.recording:
                self.discard()
            self.stopping = True
            return 'stopping'
        return 'unknown command'

    def discard(self):
        self.recording = False
        self.finish_requested = False
        error = self.recorder.stop()
        self.recording_path.unlink(missing_ok=True)
        return error

    def tick(self):
        if self.redeliver_settings is not None:
            # Cleared first: a failing paste would otherwise be retried and reported on every tick.
            settings, self.redeliver_settings = self.redeliver_settings, None
            self.output(self.last_text, settings)
        if not self.recording:
            return
        if self.finish_requested:
            self.finish(notify.TRANSCRIBING)
        elif not self.recorder.is_running():
            self.notifier.error(RuntimeError(self.discard() or 'arecord stopped'))
        elif self.clock() - self.started_at >= self.settings.max_seconds:
            self.finish(notify.AUTO_STOPPED)

    def finish(self, notice):
        self.recording = False
        self.finish_requested = False
        self.recorder.stop()
        self.notifier.show(*notice)
        if self.settings.sounds:
            # Not waited for: the recording has ended, and waiting would only delay the text.
            self.play_tone('stop', wait=False)
        try:
            try:
                text = self.model.transcribe(self.recording_path, language='ar').text.strip()
            except ValueError:
                logger.exception('could not decode the recording')
                text = ''
        finally:
            self.recording_path.unlink(missing_ok=True)
        text = process(text, self.settings)
        # The model's text is stripped, so text of only spaces or new lines comes from the user's replacements.
        if text:
            # Saved before pasting, so a failed paste can still be recovered with mustamli last.
            self.last_text = text
            self.output(text, self.settings)
        else:
            self.notifier.show(*notify.NOTHING_HEARD)

    def output(self, text, settings):
        self.deliver(text, settings)
        title = notify.COPIED_TITLE if settings.mode == 'clipboard' else notify.DONE_TITLE
        # Otherwise a text of only new lines would show as an empty notification.
        self.notifier.show(title, text if text.strip() else text.replace('\n', '↵'), 3000)

    def guarded(self, action, *args):
        # One failed recording must not take the daemon down.
        try:
            return action(*args)
        except Exception as error:
            logger.exception('%s failed', action.__name__)
            self.notifier.error(error)

    def respond(self, connection):
        # accept() hands back a blocking socket even when the listener has a timeout.
        connection.settimeout(1)
        with connection, contextlib.suppress(OSError), connection.makefile('rb') as reader:
            command = reader.readline(64).decode(errors='replace').strip()
            if client_gone(connection):
                logger.warning('dropped %r from a client that stopped waiting', command)
                return
            reply = self.guarded(self.handle, command) or 'error'
            connection.sendall(f'{reply}\n'.encode())

    def serve(self, listener):
        while not self.stopping:
            try:
                connection, _ = listener.accept()
            except TimeoutError:
                pass
            else:
                self.respond(connection)
            self.guarded(self.tick)


def client_gone(connection):
    # A client that timed out must not have its queued toggle start the microphone later.
    # Non-blocking for the peek: with a timeout set, recv() would first wait for data.
    connection.setblocking(False)
    try:
        return connection.recv(1, socket.MSG_PEEK) == b''
    except BlockingIOError:
        return False
    finally:
        connection.settimeout(1)


def acquire_lock(path):
    lock = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(lock)
        return None
    return lock


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    # Without this, kill would leave arecord recording the microphone after the daemon is gone.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    directory = runtime_dir()
    lock = acquire_lock(directory / 'daemon.lock')
    if lock is None:
        print('mustamli: the daemon is already running', file=sys.stderr)
        return 0
    notifier = Notifier()
    try:
        model = Model('ar', offline=True, threads=min(4, os.cpu_count() or 1))
    except FileNotFoundError:
        logger.exception('the Arabic model is missing; run: mustamli setup')
        notifier.show(*notify.MISSING_MODEL)
        return MISSING_MODEL_EXIT
    socket_path = directory / 'daemon.sock'
    recording_path = directory / 'recording.wav'
    recorder = Recorder()
    sounds.write_tones(directory)
    socket_path.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(socket_path))
        socket_path.chmod(0o600)
        listener.listen()
        listener.settimeout(0.5)
        logger.info('listening on %s', socket_path)
        try:
            play_tone = functools.partial(sounds.play, directory)
            Daemon(model, recorder, notifier, deliver, recording_path, play_tone=play_tone).serve(listener)
        finally:
            recorder.stop()
            recording_path.unlink(missing_ok=True)
            socket_path.unlink(missing_ok=True)
    return 0
