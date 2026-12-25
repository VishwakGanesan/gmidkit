"""The browser dashboard: pick a device, set a target, read off the size.

The page in ``web/`` does all lookups in JavaScript, with the same interpolation
as :mod:`gmidkit.lut`. This module gives it tables, either from a small local
server (:func:`serve`) or as a folder of static files (:func:`build`).
"""

from __future__ import annotations

import base64
import gzip
import json
import shutil
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, Optional, Sequence

import numpy as np

from .lut import AXES, LUT
from .tables import PREBUILT

WEB = Path(__file__).parent / "web"
WEB_PARAMS = ("id", "gm", "gds", "cgg", "cgs", "cgd", "cdd", "vth", "vdsat")
_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8"}


def encode(lut: LUT) -> str:
    """One table as JSON text.

    ``data`` is base64 of gzip of float32 values with the bytes of each parameter
    grouped by significance. ID and GM are exact, because the VGS found for a gm/Id
    near the weak-inversion limit is very sensitive to them. The others lose their low
    10 mantissa bits, which keeps them within 0.007 % and makes the file much smaller.
    """
    planes = []
    for p in WEB_PARAMS:
        bits = np.asarray(lut.data[p], "<f4").ravel().view("<u4")
        if p not in ("id", "gm"):
            bits = ((bits.astype(np.uint64) + 512) & ~np.uint64(1023)).astype("<u4")
        planes.append(bits.view(np.uint8).reshape(-1, 4).T.tobytes())
    meta = {k: lut.meta[k] for k in ("device", "polarity", "model", "W", "temp", "pdk", "corner")
            if k in lut.meta}
    return json.dumps(dict(
        meta=meta, params=WEB_PARAMS,
        axes={a: [round(float(x), 9) for x in getattr(lut, a)] for a in AXES},
        data=base64.b64encode(gzip.compress(b"".join(planes), 6, mtime=0)).decode()))


def _sources(tables: Optional[Sequence[str]]) -> Dict[str, str]:
    """Map a URL-safe key to each table's path or device name."""
    out: Dict[str, str] = {}
    for t in tables or PREBUILT:
        stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in
                       (Path(t).stem if t not in PREBUILT else t))
        key, n = stem, 2
        while key in out:
            key, n = f"{stem}_{n}", n + 1
        out[key] = str(t)
    return out


def _index(sources: Dict[str, str]) -> str:
    return json.dumps([dict(key=k, source=s) for k, s in sources.items()])


def build(out: str, tables: Optional[Sequence[str]] = None) -> Path:
    """Write the dashboard as static files that any web host can serve."""
    sources = _sources(tables)
    root = Path(out)
    (root / "data").mkdir(parents=True, exist_ok=True)
    for f in WEB.iterdir():
        if f.suffix in _TYPES:
            shutil.copyfile(f, root / f.name)
    for key, src in sources.items():
        (root / "data" / f"{key}.json").write_text(encode(LUT.load(src)))
    (root / "data" / "index.json").write_text(_index(sources))
    return root


def make_server(tables: Optional[Sequence[str]] = None, port: int = 0) -> ThreadingHTTPServer:
    """A server on 127.0.0.1. Tables are loaded when the page first asks for them."""
    sources = _sources(tables)
    pages = {f"/{f.name}": f for f in WEB.iterdir() if f.suffix in _TYPES}
    pages["/"] = WEB / "index.html"
    cache: Dict[str, bytes] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split("?")[0]
            key = path[len("/data/"):-len(".json")]
            if path in pages:
                return self._send(200, pages[path].read_bytes(), _TYPES[pages[path].suffix])
            if path == "/data/index.json":
                return self._send(200, _index(sources).encode(), "application/json")
            if path == f"/data/{key}.json" and key in sources:
                try:
                    if key not in cache:
                        cache[key] = encode(LUT.load(sources[key])).encode()
                except Exception as e:  # shown on the page, so the user knows what to fix
                    return self._send(500, str(e).encode(), "text/plain; charset=utf-8")
                return self._send(200, cache[key], "application/json")
            self._send(404, b"not found", "text/plain")

        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(tables: Optional[Sequence[str]] = None, port: int = 8130, browser: bool = True) -> None:
    """Serve the dashboard until interrupted."""
    for t in tables or ():
        if t not in PREBUILT and not Path(t).is_file():
            raise FileNotFoundError(f"No such table: {t}")
    try:
        server = make_server(tables, port)
    except OSError as e:
        raise RuntimeError(f"Cannot use port {port} ({e.strerror}). Pick another with --port.") from e
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"gmidkit dashboard: {url}  (Ctrl+C to stop)")
    if browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
