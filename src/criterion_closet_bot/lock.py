import logging
import os
import time
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger("criterion_closet_bot")

STALE_AFTER = 6 * 3600  # seconds; a lock older than this is left over from a crashed run


@contextmanager
def run_lock(output_dir: Path):
    """Stop two crawlers (list and details) from rewriting the same files at once."""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / ".lock"
    try:
        age = time.time() - path.stat().st_mtime
        if age > STALE_AFTER:
            log.warning("removing stale lock %s (%.0f hours old)", path, age / 3600)
            path.unlink(missing_ok=True)
    except FileNotFoundError:
        pass
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SystemExit(f"Another crawler is running ({path} exists). If it crashed, delete that file.")
    os.write(fd, str(os.getpid()).encode())
    os.close(fd)
    try:
        yield
    finally:
        path.unlink(missing_ok=True)
