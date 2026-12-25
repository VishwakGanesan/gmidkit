import json
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest

from gmidkit import LUT, choose_L, size, tables
from gmidkit.cli import main
from gmidkit.dashboard import encode, make_server

FIELDS = dict(W="W", id="ID", gm="gm", gds="gds", gain="gain", ft="ft", vgs="vgs", vth="vth",
              vdsat="vdsat", cgg="cgg", cgs="cgs", cgd="cgd", cdd="cdd")


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_page_agrees_with_python(lut):
    """The dashboard's JavaScript gives the same sizes as size() and choose_L()."""
    rng = np.random.default_rng(1)
    queries = []
    for i in range(60):
        q = dict(gmid=float(rng.uniform(3, 32)), L=float(rng.uniform(0.15, 2)),
                 vds=float(rng.uniform(0.05, 1.8)), vsb=float(rng.uniform(0, 0.4)))
        q["gm" if i % 2 else "id"] = float(10 ** rng.uniform(-6, -3))
        queries.append(q)
    choose = dict(gmid=12, vds=0.9, vsb=0.1, gainMin=30, ftMin=1e8)
    done = subprocess.run(["node", str(Path(__file__).with_name("lookup.js"))], text=True, check=True,
                          input=json.dumps(dict(file=json.loads(encode(lut)), queries=queries, choose=choose)),
                          stdout=subprocess.PIPE)
    out = json.loads(done.stdout)
    reached = 0
    for q, got in zip(queries, out["sizes"]):
        try:
            want = size(lut, q["gmid"], q["L"], q["vds"], q["vsb"], gm=q.get("gm"), ID=q.get("id"))
        except ValueError:
            assert got is None
            continue
        reached += 1
        for js, py in FIELDS.items():
            assert got[js] == pytest.approx(getattr(want, py), rel=1e-3), (q, js)
    assert reached > 30
    for got, want in zip(out["rows"], choose_L(lut, 12, 0.9, 0.1, 30, 1e8)):
        assert got["ok"] == want["ok"]
        assert got["gain"] == pytest.approx(want["gain"], rel=1e-3)


def test_build_writes_a_static_site(lut_file, tmp_path):
    out = tmp_path / "site"
    assert main(["dashboard", str(lut_file), "--build", str(out)]) == 0
    assert (out / "index.html").is_file() and (out / "core.js").is_file()
    index = json.loads((out / "data/index.json").read_text())
    assert index == [dict(key="syn", source=str(lut_file))]
    assert json.loads((out / "data/syn.json").read_text())["meta"]["device"] == "synthetic"


def test_server(lut_file):
    server = make_server([str(lut_file)])
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        assert b"gmidkit" in urllib.request.urlopen(url + "/").read()
        assert json.load(urllib.request.urlopen(url + "/data/syn.json"))["axes"]["L"][0] == 0.15
        for bad in ("/data/other.json", "/../pyproject.toml"):
            with pytest.raises(urllib.error.HTTPError):
                urllib.request.urlopen(url + bad)
    finally:
        server.shutdown()
        server.server_close()


def test_dashboard_reports_a_missing_table(capsys):
    assert main(["dashboard", "missing.npz", "--no-browser"]) == 1
    assert "No such table" in capsys.readouterr().err


def test_prebuilt_table_is_cached_and_checked(lut_file, tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    monkeypatch.setenv("GMIDKIT_CACHE", str(cache))
    monkeypatch.setattr(tables, "_URL", lut_file.parent.as_uri() + "/syn.npz")
    with pytest.raises(RuntimeError, match="checksum"):
        LUT.load("nfet_01v8")
    assert list(cache.iterdir()) == []  # a bad download leaves nothing behind
    monkeypatch.setitem(tables.PREBUILT, "nfet_01v8", tables._digest(lut_file))
    assert LUT.load("nfet_01v8").meta["device"] == "synthetic"
    monkeypatch.setattr(tables, "_URL", "file:///nowhere")
    LUT.load("nfet_01v8")  # served from the cache now
