"""Command line interface: ``gmidkit sweep | info | size | choose-l | plot | dashboard``."""

from __future__ import annotations

import argparse
import json
import re
import sys

from . import __version__
from .lut import LUT
from .pdk import SKY130_CORNERS, SKY130_DEVICES, sky130
from .size import choose_L, si, size
from .sweep import characterize

_SI = {"f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "meg": 1e6, "g": 1e9}


_LUT_HELP = "table .npz file, or a sky130 device name to use its prebuilt table"


def num(text: str) -> float:
    """Parse '1m', '10u', '2.5meg', '1e-3' and so on."""
    m = re.fullmatch(r"\s*([-+]?[\d.]+(?:e[-+]?\d+)?)\s*(meg|[fpnumkg])?\s*[a-z]*\s*", text.lower())
    if not m:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}")
    return float(m.group(1)) * _SI.get(m.group(2) or "", 1.0)


def nums(text: str):
    return [num(t) for t in text.split(",") if t.strip()]


def _cmd_sweep(a):
    dev = sky130(a.device, a.corner, a.pdk_root)
    print(f"Sweeping {dev.name} ({a.corner}, {a.temp} C) at L = {a.L} um, VSB = {a.vsb} V ...",
          file=sys.stderr)
    lut = characterize(dev, L=a.L, vsb=a.vsb, vgs_max=a.vmax, vgs_step=a.vgs_step,
                       vds_max=a.vmax, vds_step=a.vds_step, W=a.W, temp=a.temp,
                       ngspice=a.ngspice, jobs=a.jobs, keep_dir=a.keep,
                       meta=dict(pdk="sky130", corner=a.corner))
    lut.save(a.out)
    print(f"Wrote {a.out}: {lut!r}", file=sys.stderr)


def _cmd_info(a):
    lut = LUT.load(a.lut)
    print(repr(lut))
    meta = {k: v for k, v in lut.meta.items() if k != "includes"}
    print(json.dumps(meta, indent=2))


def _cmd_size(a):
    lut = LUT.load(a.lut)
    s = size(lut, gm_id=a.gmid, L=a.L, VDS=a.vds, VSB=a.vsb, gm=a.gm, ID=a.id)
    print(json.dumps(s.as_dict(), indent=2) if a.json else s)


def _cmd_choose(a):
    lut = LUT.load(a.lut)
    rows = choose_L(lut, a.gmid, a.vds, a.vsb, a.gain_min, a.ft_min)
    if a.json:
        print(json.dumps(rows, indent=2))
        return
    print(f"{'L (um)':>8} {'gm/gds':>9} {'fT':>11} {'ID/W':>12}  meets spec")
    for r in rows:
        print(f"{r['L']:>8g} {r['gain']:>9.1f} {si(r['ft'], 'Hz'):>11} {si(r['id_w'], 'A/um'):>12}  "
              f"{'yes' if r['ok'] else ''}")
    ok = [r for r in rows if r["ok"]]
    if ok and (a.gain_min or a.ft_min):
        print(f"\nShortest L that meets the spec: {ok[0]['L']:g} um")


def _cmd_plot(a):
    from .plot import design_charts, gmid_vs_vgs
    lut = LUT.load(a.lut)
    design_charts(lut, VDS=a.vds, VSB=a.vsb, path=a.out)
    print(f"Wrote {a.out}")
    if a.vgs_out:
        gmid_vs_vgs(lut, VDS=a.vds, VSB=a.vsb, path=a.vgs_out)
        print(f"Wrote {a.vgs_out}")


def _cmd_dashboard(a):
    from .dashboard import build, serve
    if a.build:
        print(f"Wrote {build(a.build, a.lut)}")
    else:
        serve(a.lut, a.port, not a.no_browser)


def main(argv=None):
    p = argparse.ArgumentParser(prog="gmidkit", description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sweep", help="simulate a sky130 device and write a lookup table")
    s.add_argument("device", choices=sorted(SKY130_DEVICES))
    s.add_argument("-o", "--out", required=True, help="output .npz file")
    s.add_argument("--L", type=nums, default=nums("0.15,0.18,0.25,0.35,0.5,0.75,1,1.5,2,4"),
                   help="comma-separated lengths in um")
    s.add_argument("--vsb", type=nums, default=[0.0], help="comma-separated |VSB| values in V")
    s.add_argument("--corner", choices=SKY130_CORNERS, default="tt")
    s.add_argument("--temp", type=float, default=27.0)
    s.add_argument("--W", type=float, default=5.0, help="reference width in um")
    s.add_argument("--vmax", type=float, default=1.8)
    s.add_argument("--vgs-step", type=float, default=0.01)
    s.add_argument("--vds-step", type=float, default=0.05)
    s.add_argument("--pdk-root", help="open_pdks PDK_ROOT or a sky130_fd_pr checkout")
    s.add_argument("--ngspice", default="ngspice")
    s.add_argument("-j", "--jobs", type=int, default=4)
    s.add_argument("--keep", help="keep netlists and raw output in this folder")
    s.set_defaults(func=_cmd_sweep)

    i = sub.add_parser("info", help="describe a lookup table")
    i.add_argument("lut", help=_LUT_HELP)
    i.set_defaults(func=_cmd_info)

    z = sub.add_parser("size", help="size a device for a gm/Id and a gm or ID target")
    z.add_argument("lut", help=_LUT_HELP)
    z.add_argument("--gmid", type=num, required=True)
    z.add_argument("--L", type=num, required=True, help="length in um")
    z.add_argument("--vds", type=num, required=True)
    z.add_argument("--vsb", type=num, default=0.0)
    g = z.add_mutually_exclusive_group(required=True)
    g.add_argument("--gm", type=num, help="target gm in S, e.g. 1m")
    g.add_argument("--id", type=num, help="target drain current in A, e.g. 50u")
    z.add_argument("--json", action="store_true")
    z.set_defaults(func=_cmd_size)

    c = sub.add_parser("choose-l", help="tabulate gain and fT versus L at one gm/Id")
    c.add_argument("lut", help=_LUT_HELP)
    c.add_argument("--gmid", type=num, required=True)
    c.add_argument("--vds", type=num, required=True)
    c.add_argument("--vsb", type=num, default=0.0)
    c.add_argument("--gain-min", type=num, help="minimum gm/gds in V/V")
    c.add_argument("--ft-min", type=num, help="minimum fT in Hz, e.g. 1g")
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=_cmd_choose)

    pl = sub.add_parser("plot", help="draw gm/Id design charts")
    pl.add_argument("lut", help=_LUT_HELP)
    pl.add_argument("--vds", type=num, required=True)
    pl.add_argument("--vsb", type=num, default=0.0)
    pl.add_argument("-o", "--out", default="charts.png")
    pl.add_argument("--vgs-out", help="also draw gm/Id vs VGS to this file")
    pl.set_defaults(func=_cmd_plot)

    d = sub.add_parser("dashboard", help="pick and size devices in the browser")
    d.add_argument("lut", nargs="*", help=_LUT_HELP + " (default: all prebuilt tables)")
    d.add_argument("--port", type=int, default=8130, help="local port, 0 for any free one")
    d.add_argument("--no-browser", action="store_true", help="print the address and do not open it")
    d.add_argument("--build", metavar="DIR", help="write a static site to DIR and exit")
    d.set_defaults(func=_cmd_dashboard)

    a = p.parse_args(argv)
    try:
        a.func(a)
    except (ValueError, RuntimeError, TypeError, OSError) as e:
        print(f"gmidkit: error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
