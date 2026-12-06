import os
from pathlib import Path

from platformdirs import user_state_path


def runtime_dir() -> Path:
    base = os.environ.get('XDG_RUNTIME_DIR')
    if not base:
        raise SystemExit('XDG_RUNTIME_DIR is not set; mustamli needs a desktop session')
    path = Path(base) / 'mustamli'
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def log_file() -> Path:
    return user_state_path('mustamli', ensure_exists=True) / 'daemon.log'
