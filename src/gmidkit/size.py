"""Transistor sizing from a lookup table."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import List, Optional

import numpy as np

from .lut import LUT


def si(x: float, unit: str = "") -> str:
    """Format a number with an SI prefix, e.g. 1.2e-6 -> '1.2 u'."""
    if x is None or not np.isfinite(x):
        return f"nan {unit}".strip()
    if x == 0:
        return f"0 {unit}".strip()
    prefixes = {-15: "f", -12: "p", -9: "n", -6: "u", -3: "m", 0: "", 3: "k", 6: "M", 9: "G", 12: "T"}
    exp = int(math.floor(math.log10(abs(x)) / 3) * 3)
    exp = max(-15, min(12, exp))
    return f"{x / 10 ** exp:.4g} {prefixes[exp]}{unit}".strip()


@dataclass
class Sizing:
    device: str
    L: float          # um
    W: float          # um
    gm_id: float      # 1/V
    ID: float         # A
    gm: float         # S
    gds: float        # S
    gain: float       # gm/gds, V/V
    ft: float         # Hz
    vgs: float        # |V|
    vth: float        # |V|
    vdsat: float      # |V|
    vds: float        # |V|
    vsb: float        # |V|
    cgg: float        # F
    cgs: float        # F
    cgd: float        # F
    cdd: float        # F

    def as_dict(self) -> dict:
        return asdict(self)

    def __str__(self) -> str:
        rows = [
            ("device", self.device), ("W / L", f"{self.W:.4g} um / {self.L:.4g} um"),
            ("gm/Id", f"{self.gm_id:.3g} /V"), ("ID", si(self.ID, "A")), ("gm", si(self.gm, "S")),
            ("gds", si(self.gds, "S")), ("gm/gds", f"{self.gain:.1f} V/V ({20 * math.log10(self.gain):.1f} dB)"),
            ("fT", si(self.ft, "Hz")), ("|VGS|", f"{self.vgs:.3f} V"), ("|VTH|", f"{self.vth:.3f} V"),
            ("|VDSAT|", f"{self.vdsat:.3f} V"), ("|VDS|, |VSB|", f"{self.vds:g} V, {self.vsb:g} V"),
            ("Cgg", si(self.cgg, "F")), ("Cgs", si(self.cgs, "F")), ("Cgd", si(self.cgd, "F")),
            ("Cdd", si(self.cdd, "F")),
        ]
        w = max(len(k) for k, _ in rows)
        return "\n".join(f"{k:<{w}}  {v}" for k, v in rows)


def size(lut: LUT, gm_id: float, L: float, VDS: float, VSB: float = 0.0,
         gm: Optional[float] = None, ID: Optional[float] = None) -> Sizing:
    """Size a transistor for a target gm/Id at length L.

    Give either ``gm`` (S) or ``ID`` (A); the other follows from gm/Id.
    Width comes from the current density ID/W at that inversion level, and
    capacitances are scaled from the reference width of the table.
    """
    if (gm is None) == (ID is None):
        raise TypeError("Give exactly one of gm= or ID=")
    ID = gm / gm_id if ID is None else ID
    vgs = float(lut.vgs_for(gm_id, L, VDS, VSB))
    if not np.isfinite(vgs):
        raise ValueError(f"gm/Id={gm_id} is not reachable at L={L}, VDS={VDS}, VSB={VSB}")
    q = lambda e: float(lut.lookup(e, L=L, VDS=VDS, VSB=VSB, VGS=vgs))
    W = ID / q("ID_W")
    scale = W / lut.W
    gm_val = gm_id * ID
    return Sizing(device=lut.meta.get("device", "?"), L=L, W=W, gm_id=gm_id, ID=ID, gm=gm_val,
                  gds=gm_val / q("GM_GDS"), gain=q("GM_GDS"), ft=q("FT"), vgs=vgs,
                  vth=q("VTH"), vdsat=q("VDSAT"), vds=VDS, vsb=VSB,
                  cgg=q("CGG_W") * W, cgs=q("CGS") * scale, cgd=q("CGD") * scale,
                  cdd=q("CDD") * scale)


def choose_L(lut: LUT, gm_id: float, VDS: float, VSB: float = 0.0,
             gain_min: Optional[float] = None, ft_min: Optional[float] = None) -> List[dict]:
    """Tabulate gain, fT and current density versus L at one gm/Id.

    Each row has ``ok`` set when it meets ``gain_min`` (V/V) and ``ft_min`` (Hz).
    The shortest L that is ``ok`` is usually the right pick: it is the
    fastest and smallest device that still has enough gain.
    """
    rows = []
    for L in lut.L:
        L = float(L)
        gain = float(lut.lookup("GM_GDS", L=L, VDS=VDS, VSB=VSB, GM_ID=gm_id))
        ft = float(lut.lookup("FT", L=L, VDS=VDS, VSB=VSB, GM_ID=gm_id))
        idw = float(lut.lookup("ID_W", L=L, VDS=VDS, VSB=VSB, GM_ID=gm_id))
        ok = np.isfinite(gain) and (gain_min is None or gain >= gain_min) and \
            (ft_min is None or ft >= ft_min)
        rows.append(dict(L=L, gain=gain, ft=ft, id_w=idw, ok=bool(ok)))
    return rows
