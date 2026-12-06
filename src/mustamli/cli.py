import argparse
import socket
import subprocess
import sys
import time

from . import notify
from .notify import Notifier
from .paths import log_file, runtime_dir

START_TIMEOUT = 15
# daemon.MISSING_MODEL_EXIT; not imported, because daemon.py loads tinyasr.
MISSING_MODEL_EXIT = 2


def send(command):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(30)
        try:
            client.connect(str(runtime_dir() / 'daemon.sock'))
        except (FileNotFoundError, ConnectionRefusedError):
            return None
        client.sendall(f'{command}\n'.encode())
        with client.makefile('rb') as reader:
            reply = reader.readline().decode(errors='replace').strip()
    if not reply:
        raise ConnectionError('the daemon closed the connection without replying')
    return reply


def start_daemon():
    with open(log_file(), 'ab') as log:
        return subprocess.Popen(
            [sys.executable, '-m', 'mustamli', 'daemon'],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            cwd='/',
            start_new_session=True,
        )


def report(reply):
    print(reply)
    return 1 if reply == 'error' else 0


def send_or_spawn(command, spawn=start_daemon, clock=time.monotonic, sleep=time.sleep):
    reply = send(command)
    if reply is not None:
        return report(reply)
    process = spawn()
    deadline = clock() + START_TIMEOUT
    while clock() < deadline:
        # The command's own reply proves the daemon is up, at no extra round trip.
        reply = send(command)
        if reply is not None:
            return report(reply)
        # Exit code 0 means another daemon won the lock (a double press), so keep waiting for it.
        code = process.poll()
        if code not in (None, 0):
            if code != MISSING_MODEL_EXIT:
                Notifier().show(notify.NOT_STARTED_TITLE, f'see {log_file()}', 5000)
            print(f'the daemon failed to start; see {log_file()}', file=sys.stderr)
            return 1
        sleep(0.1)
    message = f'see {log_file()}'
    Notifier().show(notify.NOT_STARTED_TITLE, message, 5000)
    print(f'the daemon did not start in time; {message}', file=sys.stderr)
    return 1


def toggle(spawn=start_daemon, clock=time.monotonic, sleep=time.sleep):
    return send_or_spawn('toggle', spawn, clock, sleep)


def control(command):
    reply = send(command)
    if reply is None:
        print('not running')
        return 0
    return report(reply)


def show_config():
    from . import config

    path = config.config_path()
    print(f'Created {path}' if config.write_template(path) else path)
    try:
        config.load(path)
    except config.ConfigError as error:
        print(f'mustamli: {error}', file=sys.stderr)
        return 1
    print('valid')
    return 0


def show_autostart(state):
    from . import autostart

    if state == 'on':
        try:
            autostart.enable(sys.executable)
        except ValueError as error:
            print(f'mustamli: {error}', file=sys.stderr)
            return 1
    elif state == 'off':
        autostart.disable()
    print('on' if autostart.is_enabled() else 'off')
    return 0


def show_devices():
    from .recorder import sources

    try:
        microphones = sources()
    except RuntimeError as error:
        print(f'mustamli: {error}', file=sys.stderr)
        return 1
    if not microphones:
        print('mustamli: no microphones found', file=sys.stderr)
        return 1
    width = max(len(name) for name, _ in microphones)
    for name, description in microphones:
        print(f'{name:{width}}  {description}')
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog='mustamli', description='Offline Arabic voice dictation for the Linux desktop.'
    )
    commands = parser.add_subparsers(dest='command', required=True, metavar='command')
    setup_parser = commands.add_parser('setup', help='check the tools, download the model and add the shortcut')
    setup_parser.add_argument('--shortcut', metavar='ACCEL', help="shortcut to register, e.g. '<Control><Alt>d'")
    commands.add_parser('toggle', help='start dictation, or stop it and paste the text')
    commands.add_parser('cancel', help='stop dictation without pasting')
    commands.add_parser('last', help='paste (or copy, in clipboard mode) the last dictated text again')
    commands.add_parser('status', help='show whether dictation is recording')
    commands.add_parser('start', help='start the background daemon, so the first dictation needs no wait')
    commands.add_parser('stop', help='stop the background daemon')
    autostart_parser = commands.add_parser(
        'autostart', help='show whether the daemon starts at login, or turn it on/off'
    )
    autostart_parser.add_argument('state', nargs='?', choices=('on', 'off'))
    commands.add_parser('config', help='create the settings file if needed, show its path and check it')
    commands.add_parser('devices', help='list the microphones that can be set in the settings file')
    shortcut_parser = commands.add_parser('shortcut', help='show the dictation shortcut, or change it (Cinnamon)')
    shortcut_parser.add_argument('accelerator', nargs='?', metavar='ACCEL', help="new shortcut, e.g. '<Control><Alt>d'")
    # Without help= the command is left out of --help; help=argparse.SUPPRESS would print '==SUPPRESS=='.
    commands.add_parser('daemon')
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    # Imported on demand so a shortcut press does not pay for loading tinyasr and PyAV.
    if args.command == 'daemon':
        from .daemon import main as run_daemon

        return run_daemon()
    if args.command == 'setup':
        from .setup import main as run_setup

        return run_setup(args.shortcut)
    if args.command == 'shortcut':
        from .setup import shortcut

        return shortcut(args.accelerator)
    try:
        if args.command == 'toggle':
            return toggle()
        if args.command == 'start':
            return send_or_spawn('status')
        if args.command == 'autostart':
            return show_autostart(args.state)
        if args.command == 'config':
            return show_config()
        if args.command == 'devices':
            return show_devices()
        return control(args.command)
    except OSError as error:
        print(f'mustamli: {error}', file=sys.stderr)
        return 1
