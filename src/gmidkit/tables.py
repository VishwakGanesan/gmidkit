"""Prebuilt sky130 tables, downloaded on first use and cached.

The tables are about 8 MB each, so they live in the GitHub repository and not in
the PyPI package. ``LUT.load("nfet_01v8")`` fetches the one it needs.
"""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

# A fixed commit, so a released version always gets the tables it was tested with.
_COMMIT = "bf076dd6d0e44e633491327544d425f5842a515d"
_URL = "https://raw.githubusercontent.com/VishwakGanesan/gmidkit/{commit}/tables/{file}"

# Device name -> SHA-256 of tables/sky130_<device>_tt.npz (tt corner, 27 C).
PREBUILT = {
    "nfet_01v8": "24b22f5ed034a3b64573ab23b6ce7e2cf8125c913bd735fafe233a0e7c152f11",
    "nfet_01v8_lvt": "943ee763982d3c6757b86d1a9549369795adcc1f9529083abde645876e6c4ba3",
    "pfet_01v8": "e61d90ad751e9be8ed22ec54fbc29b0594a5ae5926d0ad36e977d7e604d70c6a",
    "pfet_01v8_lvt": "6391835dd1997dd39cc35bc0e46a257a5885146e8fff66164f95b57ad9c50647",
    "pfet_01v8_hvt": "a6789460f028ce7ddf53dc3ead7d6b81f7d4b05de22dcaeeae7e57a0252d2533",
}


def cache_dir() -> Path:
    """``$GMIDKIT_CACHE``, or ``gmidkit`` under the user's cache folder."""
    if os.environ.get("GMIDKIT_CACHE"):
        return Path(os.environ["GMIDKIT_CACHE"]).expanduser()
    base = os.environ.get("XDG_CACHE_HOME") or os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".cache") / "gmidkit"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(device: str) -> Path:
    """Path of the prebuilt table for ``device``, downloading it if needed."""
    if device not in PREBUILT:
        raise ValueError(f"No prebuilt table for {device!r}. Choose from {sorted(PREBUILT)}")
    name = f"sky130_{device}_tt.npz"
    path = cache_dir() / name
    if path.is_file() and _digest(path) == PREBUILT[device]:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading the prebuilt {device} table to {path} ...", file=sys.stderr)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as out, \
                urllib.request.urlopen(_URL.format(commit=_COMMIT, file=name), timeout=60) as r:
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                out.write(chunk)
        if _digest(Path(tmp)) != PREBUILT[device]:
            raise RuntimeError(f"The downloaded {name} is damaged (checksum mismatch). Try again.")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return path


def resolve(source) -> Path:
    """A file path as given, or the prebuilt table when ``source`` is a device name."""
    path = Path(source)
    if not path.exists() and str(source) in PREBUILT:
        return fetch(str(source))
    return path
