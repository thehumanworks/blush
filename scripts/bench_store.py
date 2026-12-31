"""Read only the names of write-ahead logs in disposable benchmark homes."""
from pathlib import Path


def wal_names(home):
    names = sorted(path.name for path in (Path(home) / "mail-v1").glob("wal-*.log"))
    if not names:
        raise RuntimeError("expected a live write-ahead log in the benchmark home")
    return names
