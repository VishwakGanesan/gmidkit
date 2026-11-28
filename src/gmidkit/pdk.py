"""PDK and device descriptions.

A :class:`Device` knows how to write the model-include lines and the instance
line for one transistor flavour. Built-in presets cover the SkyWater sky130
1.8 V devices, and work with either

* an open_pdks install (``$PDK_ROOT/sky130A/libs.tech/ngspice/sky130.lib.spice``), or
* a plain checkout of ``google/skywater-pdk-libs-sky130_fd_pr`` (``models/`` and ``cells/``).

Any other PDK (GF180MCU, IHP SG13G2, ...) can be used by building a
:class:`Device` with your own ``includes`` and ``instance`` template.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Sequence

SKY130_CORNERS = ("tt", "ff", "ss", "fs", "sf")

# 1.8 V core devices. Minimum L in microns, per the sky130 model bins.
SKY130_DEVICES = {
    "nfet_01v8": dict(polarity="n", lmin=0.15),
    "pfet_01v8": dict(polarity="p", lmin=0.15),
    "nfet_01v8_lvt": dict(polarity="n", lmin=0.15),
    "pfet_01v8_lvt": dict(polarity="p", lmin=0.35),
    "pfet_01v8_hvt": dict(polarity="p", lmin=0.15),
}


@dataclass
class Device:
    """One transistor flavour, as ngspice needs to see it.

    Attributes:
        name: Short name, e.g. ``"nfet_01v8"``.
        polarity: ``"n"`` or ``"p"``.
        includes: Netlist lines that load the models (``.lib``/``.include``/``.param``/``.option``).
        model: Model or subcircuit name used on the instance line.
        instance: Template for the instance line. ``{d} {g} {s} {b}`` are nodes,
            ``{model}``, ``{w}``, ``{l}``, ``{nf}`` are filled in.
        op_prefix: Name of the internal device that holds operating-point
            values, as used in ``@<op_prefix>[gm]``.
        lmin: Minimum channel length (um), for sanity checks only.
        spiceinit: Lines written to ``.spiceinit`` in the run directory.
    """

    name: str
    polarity: str
    includes: List[str]
    model: str
    instance: str = "xm1 {d} {g} {s} {b} {model} w={w} l={l} nf={nf}"
    op_prefix: str = ""
    lmin: float = 0.0
    spiceinit: List[str] = field(default_factory=lambda: ["set ngbehavior=hsa", "set ng_nomodcheck"])

    def __post_init__(self):
        if self.polarity not in ("n", "p"):
            raise ValueError("polarity must be 'n' or 'p'")
        if not self.op_prefix:
            self.op_prefix = f"m.xm1.m{self.model}"


def find_sky130(pdk_root: Optional[os.PathLike] = None) -> Path:
    """Locate sky130 models.

    Search order: the ``pdk_root`` argument, ``$PDK_ROOT``, ``$SKY130_MODELS``,
    then ``~/.volare``. Returns either the ``sky130.lib.spice`` file of an
    open_pdks install or the root of an ``sky130_fd_pr`` checkout.
    """
    candidates = []
    for base in (pdk_root, os.environ.get("PDK_ROOT"), os.environ.get("SKY130_MODELS"),
                 Path.home() / ".volare"):
        if base:
            candidates.append(Path(base).expanduser())
    for base in candidates:
        for lib in (base / "sky130A/libs.tech/ngspice/sky130.lib.spice",
                    base / "libs.tech/ngspice/sky130.lib.spice",
                    base if base.name == "sky130.lib.spice" else None):
            if lib is not None and lib.is_file():
                return lib
        if (base / "models/sky130.lib.spice").is_file() and (base / "cells").is_dir():
            return base
    raise FileNotFoundError(
        "Could not find sky130 models. Install them with `volare enable` "
        "(open_pdks) or clone google/skywater-pdk-libs-sky130_fd_pr, then pass "
        "--pdk-root or set PDK_ROOT.")


def _fd_pr_includes(root: Path, dev: str, corner: str) -> List[str]:
    """Minimal include set for a raw sky130_fd_pr checkout.

    Loading the full sky130.lib.spice from the raw repo fails in ngspice
    (it references cells that are not in the repo layout), so we load only
    the global parameters plus the one device we sweep.
    """
    models = root / "models"
    cell = root / "cells" / dev
    corner_file = cell / f"sky130_fd_pr__{dev}__{corner}.corner.spice"
    if not corner_file.is_file():
        raise FileNotFoundError(f"No {corner} corner for {dev}: {corner_file}")
    # The global .param block of all.spice, without its .include lines.
    params = []
    in_param = False
    for line in (models / "all.spice").read_text().splitlines():
        if line.startswith(".param"):
            in_param = True
        elif in_param and line.startswith(".include"):
            break
        if in_param:
            params.append(line)
    lines = [
        ".option scale=1.0u",
        ".param mc_mm_switch=0 mc_pr_switch=0",
        f'.include "{models / "parameters/lod.spice"}"',
        *params,
    ]
    mismatch = cell / f"sky130_fd_pr__{dev}__mismatch.corner.spice"
    if mismatch.is_file():
        lines.append(f'.include "{mismatch}"')
    lines.append(f'.include "{corner_file}"')
    return lines


def sky130(dev: str = "nfet_01v8", corner: str = "tt",
           pdk_root: Optional[os.PathLike] = None) -> Device:
    """Return a :class:`Device` for a sky130 1.8 V transistor."""
    if dev not in SKY130_DEVICES:
        raise ValueError(f"Unknown sky130 device {dev!r}. Choose from {sorted(SKY130_DEVICES)}")
    if corner not in SKY130_CORNERS:
        raise ValueError(f"Unknown corner {corner!r}. Choose from {SKY130_CORNERS}")
    loc = find_sky130(pdk_root)
    if loc.is_file():  # open_pdks combined library
        includes = [f'.lib "{loc}" {corner}']
    else:
        includes = _fd_pr_includes(loc, dev, corner)
    info = SKY130_DEVICES[dev]
    return Device(name=dev, polarity=info["polarity"], includes=includes,
                  model=f"sky130_fd_pr__{dev}", lmin=info["lmin"])


def available(pdk: str = "sky130") -> Sequence[str]:
    if pdk != "sky130":
        raise ValueError("Only the sky130 preset is built in; build a Device for other PDKs.")
    return tuple(SKY130_DEVICES)
