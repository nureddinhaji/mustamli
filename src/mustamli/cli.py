import argparse
import socket
import subprocess
import sys
import time
from pathlib import Path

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
            print(f'mustamli: the daemon failed to start; see {log_file()}', file=sys.stderr)
            return 1
        sleep(0.1)
    message = f'see {log_file()}'
    Notifier().show(notify.NOT_STARTED_TITLE, message, 5000)
    print(f'mustamli: the daemon did not start in time; {message}', file=sys.stderr)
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


def uninstall_command():
    # The package cannot remove the environment it runs from, so the right command is only printed.
    prefix = Path(sys.prefix)
    if (prefix / 'uv-receipt.toml').exists():
        return 'uv tool uninstall mustamli'
    if (prefix / 'pipx_metadata.json').exists():
        return 'pipx uninstall mustamli'
    return 'pip uninstall mustamli   (or uv tool uninstall / pipx uninstall, whichever installed it)'


def uninstall():
    from platformdirs import user_cache_path, user_state_path

    from . import autostart, config
    from .setup import GsettingsError, is_cinnamon, remove_cinnamon

    code = 0
    # Each step runs even if an earlier one failed, so one problem never leaves the rest behind.
    # The daemon goes last: a shortcut press or login in between would only start it again.
    if is_cinnamon():
        try:
            print('Shortcut: removed' if remove_cinnamon() else 'Shortcut: none found')
        except (OSError, ValueError, GsettingsError) as error:
            print(f'mustamli: could not remove the shortcut: {error}', file=sys.stderr)
            code = 1
    else:
        print('Shortcut: remove the one you added in your keyboard settings')
    try:
        autostart.disable()
        print('Autostart: off')
    except OSError as error:
        print(f'mustamli: could not turn autostart off: {error}', file=sys.stderr)
        code = 1
    try:
        print(f'Daemon: {send("stop") or "not running"}')
    except (OSError, SystemExit) as error:
        # runtime_dir() exits when XDG_RUNTIME_DIR is unset, as over ssh.
        print(f'mustamli: could not stop the daemon: {error}', file=sys.stderr)
        code = 1
    print('Kept, delete them yourself if no longer needed:')
    print(f'  settings: {config.config_path()}')
    # Not log_file(): it would create the folder again while uninstalling.
    print(f'  log: {user_state_path("mustamli")}')
    print(f'  model, shared with other TinyASR programs: {user_cache_path("tinyasr")}')
    print(f'To remove mustamli itself, run: {uninstall_command()}')
    return code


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


class VersionAction(argparse.Action):
    # argparse's own version action needs the string up front, and reading it costs every shortcut press.
    def __init__(self, option_strings, dest, **kwargs):
        super().__init__(option_strings, dest, nargs=0, default=argparse.SUPPRESS, help='show the version and exit')

    def __call__(self, parser, namespace, values, option_string=None):
        from importlib.metadata import version

        print(f'mustamli {version("mustamli")}')
        parser.exit()


def build_parser():
    parser = argparse.ArgumentParser(
        prog='mustamli', description='Offline Arabic voice dictation for the Linux desktop.'
    )
    parser.add_argument('--version', action=VersionAction)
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
    commands.add_parser('doctor', help='check everything mustamli needs, without recording')
    commands.add_parser('uninstall', help='remove the shortcut, autostart and daemon before uninstalling')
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
    if args.command == 'doctor':
        from .doctor import main as run_doctor

        return run_doctor()
    try:
        if args.command == 'toggle':
            return toggle()
        if args.command == 'start':
            return send_or_spawn('status')
        if args.command == 'autostart':
            return show_autostart(args.state)
        if args.command == 'uninstall':
            return uninstall()
        if args.command == 'config':
            return show_config()
        if args.command == 'devices':
            return show_devices()
        return control(args.command)
    except OSError as error:
        print(f'mustamli: {error}', file=sys.stderr)
        return 1
