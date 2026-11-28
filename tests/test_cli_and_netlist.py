import json

import numpy as np
import pytest

from gmidkit.cli import main, num
from gmidkit.pdk import Device
from gmidkit.sweep import build_netlist


@pytest.mark.parametrize("text,value", [("1m", 1e-3), ("50u", 50e-6), ("2.5meg", 2.5e6),
                                        ("1e-3", 1e-3), ("1g", 1e9), ("10uA", 10e-6), ("15", 15.0)])
def test_num(text, value):
    assert num(text) == pytest.approx(value)


def _dev(pol):
    return Device(name="x", polarity=pol, includes=['.lib "m.lib" tt'], model="mymos")


def test_netlist_nmos():
    net = build_netlist(_dev("n"), 0.5, [0.0, 0.3], np.arange(0, 1.81, 0.1), np.arange(0, 1.81, 0.3),
                        5.0, 1, 27, ["a.txt", "b.txt"])
    assert "xm1 d g 0 b mymos w=5.0 l=0.5 nf=1" in net
    assert "alter vb dc = -0.3" in net
    assert "dc vg 0 1.8 0.1 vd 0 1.8 0.3" in net
    assert "@m.xm1.mmymos[gm]" in net
    assert net.count("wrdata") == 2


def test_netlist_pmos_negates_bias():
    net = build_netlist(_dev("p"), 0.5, [0.3], np.arange(0, 1.81, 0.1), np.arange(0, 1.81, 0.3),
                        5.0, 1, 27, ["a.txt"])
    assert "alter vb dc = 0.3" in net
    assert "dc vg 0 -1.8 -0.1 vd 0 -1.8 -0.3" in net


def test_cli_size_and_choose(lut_file, capsys):
    assert main(["size", str(lut_file), "--gmid", "15", "--L", "0.5", "--vds", "0.9",
                 "--gm", "1m", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["gm"] == pytest.approx(1e-3)
    assert main(["choose-l", str(lut_file), "--gmid", "12", "--vds", "0.9",
                 "--gain-min", "30"]) == 0
    assert "Shortest L" in capsys.readouterr().out


def test_cli_reports_errors(lut_file, capsys):
    assert main(["size", str(lut_file), "--gmid", "15", "--L", "9", "--vds", "0.9",
                 "--gm", "1m"]) == 1
    assert "outside the table range" in capsys.readouterr().err


def test_cli_plot(lut_file, tmp_path):
    pytest.importorskip("matplotlib")
    out = tmp_path / "c.png"
    assert main(["plot", str(lut_file), "--vds", "0.9", "-o", str(out),
                 "--vgs-out", str(tmp_path / "v.png")]) == 0
    assert out.stat().st_size > 10_000
