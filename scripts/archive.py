#!/usr/bin/env python3
"""Archive an already-built executable and a fixed set of companion files."""
import gzip
import hashlib
import io
from pathlib import Path
import re
import sys
import tarfile

bundle, binary, installer, guide, blood, browser, destination = sys.argv[1:]
if not re.fullmatch(r"blush-[0-9][0-9a-z.-]*-(linux-x86_64|macos-arm64)", bundle):
    raise SystemExit("invalid Blush package name")
files = {
    "blush": (binary, 0o755),
    ".blush-browser": (Path(browser) / ".blush-browser", 0o755),
    ".blush-browser-NOTICES.txt": (Path(browser) / ".blush-browser-NOTICES.txt", 0o644),
    "install": (installer, 0o755),
    "README.md": (guide, 0o644),
    "BLOOD-LICENSE.txt": (Path(blood) / "LICENSE", 0o644),
    "UNICODE-LICENSE.txt": (Path(blood) / "UNICODE-LICENSE.txt", 0o644),
    "BLOOD-THIRD-PARTY-NOTICES.md": (Path(blood) / "THIRD-PARTY-NOTICES.md", 0o644),
}
archive = Path(destination) / (bundle + ".tar.gz")
with archive.open("xb") as out, gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as gz:
    with tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        root = tarfile.TarInfo(bundle)
        root.type = tarfile.DIRTYPE
        root.mode = 0o755
        tar.addfile(root)
        for name, (path, mode) in files.items():
            data = Path(path).read_bytes()
            if not data:
                raise SystemExit(f"empty file: {name}")
            entry = tarfile.TarInfo(f"{bundle}/{name}")
            entry.size = len(data)
            entry.mode = mode
            tar.addfile(entry, io.BytesIO(data))

digest = hashlib.sha256(archive.read_bytes()).hexdigest()
with archive.with_suffix(".gz.sha256").open("x") as checksum:
    checksum.write(f"{digest}  {archive.name}\n")
print(digest, archive.name)
