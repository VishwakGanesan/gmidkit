"""Characterize a transistor in ngspice and build a lookup table.

The sweep holds the source at ground and steps VGS and VDS with a nested DC
sweep, once per (L, VSB) pair. For a PMOS the applied voltages are negated, so
every value in the table is a magnitude (|VGS|, |VDS|, |VSB|, |ID|).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional, Sequence

import numpy as np

from .lut import LUT, PARAMS
from .pdk import Device

# ngspice operating-point names for each table parameter (BSIM4).
_NG_NAMES = {p: p for p in PARAMS}


def _grid(stop: float, step: float) -> np.ndarray:
    n = int(round(stop / step))
    return np.round(np.arange(n + 1) * step, 9)


def build_netlist(device: Device, L: float, vsb_list: Sequence[float], vgs: np.ndarray,
                  vds: np.ndarray, W: float, nf: int, temp: float, outfiles: Sequence[str]) -> str:
    sign = 1.0 if device.polarity == "n" else -1.0
    gstep = sign * (vgs[1] - vgs[0])
    dstep = sign * (vds[1] - vds[0])
    vecs = " ".join(f"@{device.op_prefix}[{_NG_NAMES[p]}]" for p in PARAMS)
    inst = device.instance.format(d="d", g="g", s="0", b="b", model=device.model,
                                  w=W, l=L, nf=nf)
    lines = [f"* gmidkit sweep: {device.name} L={L}", *device.includes,
             f".temp {temp}", "vg g 0 0", "vd d 0 0", "vb b 0 0", inst, ".control",
             "set wr_singlescale", "set wr_vecnames", "option numdgt=8",
             f"save {vecs}"]
    for vsb, out in zip(vsb_list, outfiles):
        lines += [f"alter vb dc = {-sign * vsb + 0.0:.6g}",
                  f"dc vg {sign * vgs[0] + 0.0:.6g} {sign * vgs[-1]:.6g} {gstep:.6g} "
                  f"vd {sign * vds[0] + 0.0:.6g} {sign * vds[-1]:.6g} {dstep:.6g}",
                  f"wrdata {out} {vecs}"]
    # BSIM4 operating-point capacitances in ngspice are intrinsic only, so we
    # also print the overlap capacitances (F/m) of the bin that was used.
    lines += [f"showmod {device.op_prefix} : cgso cgdo", ".endc", ".end", ""]
    return "\n".join(lines)


def _read_wrdata(path: Path, nvgs: int, nvds: int) -> np.ndarray:
    data = np.loadtxt(path, skiprows=1, ndmin=2)
    if data.shape[0] != nvgs * nvds:
        raise RuntimeError(f"{path}: expected {nvgs * nvds} rows, got {data.shape[0]}. "
                           "ngspice may have dropped a sweep point; try a step that divides the range.")
    # Column 0 is the sweep scale; then one column per parameter.
    # Rows are ordered VGS-inner, VDS-outer.
    return data[:, 1:].reshape(nvds, nvgs, len(PARAMS))


def _overlaps(log: str) -> dict:
    found = dict(re.findall(r"^\s*(cgso|cgdo)\s+([-+0-9.eE]+)\s*$", log, re.M))
    return {k: float(found.get(k, 0.0)) for k in ("cgso", "cgdo")}


def _run_one(device: Device, L: float, vsb: Sequence[float], vgs, vds, W, nf, temp,
             ngspice: str, keep: Optional[Path]) -> np.ndarray:
    tmp = Path(tempfile.mkdtemp(prefix="gmidkit_"))
    try:
        outs = [f"out_{i}.txt" for i in range(len(vsb))]
        (tmp / ".spiceinit").write_text("\n".join(device.spiceinit) + "\n")
        net = build_netlist(device, L, vsb, vgs, vds, W, nf, temp, outs)
        (tmp / "sweep.sp").write_text(net)
        proc = subprocess.run([ngspice, "-b", "sweep.sp"], cwd=tmp, capture_output=True,
                              text=True, timeout=3600)
        log = proc.stdout + proc.stderr
        missing = [o for o in outs if not (tmp / o).is_file()]
        if missing:
            raise RuntimeError(f"ngspice failed for L={L}:\n{log[-3000:]}")
        if keep is not None:
            dst = keep / f"L{L:g}"
            shutil.copytree(tmp, dst, dirs_exist_ok=True)
        return (np.stack([_read_wrdata(tmp / o, len(vgs), len(vds)) for o in outs]),
                _overlaps(proc.stdout))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def characterize(device: Device, L: Sequence[float], vsb: Sequence[float] = (0.0,),
                 vgs_max: float = 1.8, vgs_step: float = 0.01,
                 vds_max: float = 1.8, vds_step: float = 0.05,
                 W: float = 5.0, nf: int = 1, temp: float = 27.0,
                 ngspice: str = "ngspice", jobs: int = 4,
                 keep_dir: Optional[str] = None, meta: Optional[dict] = None) -> LUT:
    """Run the sweeps and return a :class:`~gmidkit.lut.LUT`.

    Args:
        device: What to sweep (see :func:`gmidkit.pdk.sky130`).
        L: Channel lengths in um. Each one is a separate ngspice run.
        vsb: Source-to-bulk voltages (magnitudes) in V.
        vgs_max, vgs_step, vds_max, vds_step: Bias grid in V.
        W: Reference width in um. Width-normalized quantities (ID/W, CGG/W)
            are what transfer to other widths.
        nf: Number of fingers.
        temp: Temperature in Celsius.
        jobs: Parallel ngspice processes.
        keep_dir: If set, copy each run's netlist and raw output there.
    """
    if shutil.which(ngspice) is None:
        raise FileNotFoundError(f"ngspice executable {ngspice!r} not found on PATH")
    L = sorted(float(x) for x in L)
    vsb = sorted(float(x) for x in vsb)
    if device.lmin and L[0] < device.lmin - 1e-9:
        raise ValueError(f"L={L[0]} is below the minimum {device.lmin} um for {device.name}")
    vgs = _grid(vgs_max, vgs_step)
    vds = _grid(vds_max, vds_step)
    keep = Path(keep_dir) if keep_dir else None
    if keep:
        keep.mkdir(parents=True, exist_ok=True)

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futs = [pool.submit(_run_one, device, l, vsb, vgs, vds, W, nf, temp, ngspice, keep)
                for l in L]
        results = [f.result() for f in futs]
    blocks = [r[0] for r in results]

    # blocks[iL] has shape (VSB, VDS, VGS, P) -> table (P, L, VSB, VDS, VGS)
    raw = np.stack(blocks).transpose(4, 0, 1, 2, 3)
    data = {p: raw[i] for i, p in enumerate(PARAMS)}
    # Store magnitudes so NMOS and PMOS tables read the same way.
    data = {p: np.abs(v) for p, v in data.items()}
    # Add gate-source and gate-drain overlap capacitance (F/m times W) per L.
    w_m = W * 1e-6  # BSIM4 W is the total width across fingers
    cgso = np.array([r[1]["cgso"] for r in results])[:, None, None, None] * w_m
    cgdo = np.array([r[1]["cgdo"] for r in results])[:, None, None, None] * w_m
    data["cgs"] = data["cgs"] + cgso
    data["cgd"] = data["cgd"] + cgdo
    data["cgg"] = data["cgg"] + cgso + cgdo
    data["cdd"] = data["cdd"] + cgdo + data["capbd"]
    info = dict(device=device.name, polarity=device.polarity, model=device.model,
                W=W, nf=nf, temp=temp, includes=device.includes,
                cgso=[r[1]["cgso"] for r in results], cgdo=[r[1]["cgdo"] for r in results],
                caps="CGG/CGS/CGD include overlap; CDD includes overlap and junction (AD=AS=0)",
                vsb_note="all voltages and currents are magnitudes")
    info.update(meta or {})
    return LUT(L=np.array(L), vsb=np.array(vsb), vds=vds, vgs=vgs, data=data, meta=info)
