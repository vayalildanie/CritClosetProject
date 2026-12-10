import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .errors import IncompleteCrawlError

# A fresh crawl with fewer than this share of the previous run's rows is treated as truncated, not as removals.
MIN_KEEP_RATIO = 0.9


def check_not_truncated(label: str, previous: list[dict] | None, current: list[dict],
                        min_ratio: float = MIN_KEEP_RATIO) -> None:
    """Raise IncompleteCrawlError if `current` is empty or much smaller than `previous`.

    Called before overwriting a data file, so one bad page cannot show up as mass removals in the diff.
    """
    if not current:
        raise IncompleteCrawlError(f"{label}: crawl returned no rows")
    if previous and len(current) < len(previous) * min_ratio:
        raise IncompleteCrawlError(
            f"{label}: crawl returned {len(current)} rows, previous run had {len(previous)} "
            f"(below {min_ratio:.0%}); not writing. Check the site, then rerun with --allow-shrink if the drop is real."
        )


@contextmanager
def _atomic(path: Path, **kwargs):
    """Write to a temp file in the same folder, then replace `path`, so a crash never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", **kwargs) as f:
            yield f
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write_json(records, path: Path) -> None:
    with _atomic(path) as f:
        json.dump(records, f, indent=2, ensure_ascii=False)


def read_json(path: Path) -> list[dict] | None:
    """Return the records in `path`, or None if there is no previous run (or the file is unreadable)."""
    try:
        with path.open(encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def carry_over(previous: list[dict] | None, current: list[dict], key: str, fields) -> list[dict]:
    """Copy `fields` from `previous` records onto `current` records with the same `key`.

    Used so a rerun of the list crawler keeps the data another crawler added to the file. Records that are new
    get nothing, and previous records that are gone are dropped.
    """
    if not previous:
        return current
    old_by_key = {r[key]: r for r in previous if r.get(key)}
    for rec in current:
        old = old_by_key.get(rec.get(key))
        if old:
            rec.update({f: old[f] for f in fields if f in old})
    return current
