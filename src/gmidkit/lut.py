"""Lookup tables of transistor operating points, and gm/Id style queries.

A :class:`LUT` holds simulated small-signal values on a 4-D grid
``(L, VSB, VDS, VGS)``. Queries follow the method in Jespers & Murmann,
*Systematic Design of Analog CMOS Circuits* (2017):

* ``lut.lookup("GM_GDS", L=0.5, VGS=0.7, VDS=0.9)`` reads a value at a bias point.
* ``lut.lookup("ID_W", GM_ID=15, L=0.5, VDS=0.9)`` reads a value at a given
  inversion level (gm/Id), which is how you size a device.

Expressions can be a base parameter (``ID``, ``GM``, ``GDS``, ``GMBS``,
``CGG``, ``CGS``, ``CGD``, ``CDD``, ``VTH``, ``VDSAT``), a ratio of two of them
written ``A_B`` (``GM_ID``, ``GM_GDS``, ``GM_CGG``), junction caps ``CAPBD``/``CAPBS``, a per-width value ``A_W``
(``ID_W``, ``CGG_W``), or one of ``FT`` (gm / 2 pi Cgg, in Hz), ``VA``
(Id / gds, the Early voltage) and ``FOM`` (gm/Id times fT).

Ratios are formed on the simulation grid before interpolating, which is more
accurate than interpolating the numerator and denominator separately.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional, Union

import numpy as np

PARAMS = ("id", "gm", "gds", "gmbs", "cgg", "cgs", "cgd", "cdd", "vth", "vdsat", "capbd", "capbs")
AXES = ("L", "vsb", "vds", "vgs")

ArrayLike = Union[float, np.ndarray, list]

# Weak-inversion points with drain current below this fraction of the
# table maximum are numerically noisy, so gm/Id searches ignore them.
_ID_FLOOR = 1e-10


@dataclass
class LUT:
    L: np.ndarray
    vsb: np.ndarray
    vds: np.ndarray
    vgs: np.ndarray
    data: Dict[str, np.ndarray]
    meta: dict = field(default_factory=dict)

    # ------------------------------------------------------------------ I/O
    def save(self, path: Union[str, Path]) -> None:
        arrays = {f"ax_{a}": getattr(self, a) for a in AXES}
        # float32 keeps ~7 significant digits, well past model accuracy, at half the size.
        arrays.update({f"p_{k}": np.asarray(v, np.float32) for k, v in self.data.items()})
        np.savez_compressed(path, meta=json.dumps(self.meta), **arrays)

    @classmethod
    def load(cls, path: Union[str, Path]) -> "LUT":
        """Read a table from a ``.npz`` file, or a prebuilt one by device name.

        ``LUT.load("nfet_01v8")`` downloads the prebuilt sky130 table on first use.
        """
        from .tables import resolve
        with np.load(resolve(path), allow_pickle=False) as z:
            axes = {a: z[f"ax_{a}"] for a in AXES}
            data = {k[2:]: z[k].astype(np.float64) for k in z.files if k.startswith("p_")}
            meta = json.loads(str(z["meta"]))
        return cls(data=data, meta=meta, **axes)

    @property
    def W(self) -> float:
        return float(self.meta.get("W", 1.0))

    @property
    def shape(self):
        return tuple(len(getattr(self, a)) for a in AXES)

    def __repr__(self) -> str:
        d = self.meta.get("device", "?")
        return (f"LUT({d}, L={[round(float(x), 4) for x in self.L]} um, VSB={[float(x) for x in self.vsb]} V, "
                f"VDS 0..{self.vds[-1]:g} V ({len(self.vds)} pts), "
                f"VGS 0..{self.vgs[-1]:g} V ({len(self.vgs)} pts), W={self.W:g} um)")

    # ---------------------------------------------------------- expressions
    def _grid_expr(self, expr: str) -> np.ndarray:
        e = expr.upper()
        d = {k.upper(): v for k, v in self.data.items()}
        with np.errstate(divide="ignore", invalid="ignore"):
            if e in d:
                return d[e]
            if e == "FT":
                return d["GM"] / (2 * np.pi * d["CGG"])
            if e == "VA":
                return d["ID"] / d["GDS"]
            if e == "FOM":
                return d["GM"] / d["ID"] * d["GM"] / (2 * np.pi * d["CGG"])
            if "_" in e:
                a, b = e.split("_", 1)
                if b == "W" and a in d:
                    return d[a] / self.W
                if a in d and b in d:
                    return d[a] / d[b]
        raise KeyError(f"Unknown expression {expr!r}")

    # -------------------------------------------------------- interpolation
    def _axis_weights(self, name: str, value: float):
        ax = getattr(self, name)
        if len(ax) == 1:
            if not np.isclose(value, ax[0], atol=1e-9):
                raise ValueError(f"{name}={value} requested but table only has {name}={ax[0]}")
            return [(0, 1.0)]
        if value < ax[0] - 1e-9 or value > ax[-1] + 1e-9:
            raise ValueError(f"{name}={value} is outside the table range [{ax[0]}, {ax[-1]}]")
        i = int(np.clip(np.searchsorted(ax, value) - 1, 0, len(ax) - 2))
        t = float(np.clip((value - ax[i]) / (ax[i + 1] - ax[i]), 0.0, 1.0))
        return [(i, 1.0 - t), (i + 1, t)]

    def _curve(self, grid: np.ndarray, L: float, vsb: float, vds: float) -> np.ndarray:
        """Values along the full VGS axis at one (L, VSB, VDS) point."""
        out = np.zeros(len(self.vgs))
        for i, wi in self._axis_weights("L", L):
            for j, wj in self._axis_weights("vsb", vsb):
                for k, wk in self._axis_weights("vds", vds):
                    w = wi * wj * wk
                    if w:
                        out = out + w * grid[i, j, k]
        return out

    def vgs_for(self, GM_ID: ArrayLike, L: ArrayLike, VDS: ArrayLike, VSB: ArrayLike = 0.0):
        """|VGS| that gives the requested gm/Id (searching from strong to weak inversion)."""
        gmid_grid = self._grid_expr("GM_ID")
        id_grid = self.data["id"]
        floor = _ID_FLOOR * np.nanmax(id_grid)
        g, l, vd, vb = np.broadcast_arrays(*(np.asarray(x, float) for x in (GM_ID, L, VDS, VSB)))
        out = np.full(g.shape, np.nan)
        for idx in np.ndindex(g.shape):
            curve = self._curve(gmid_grid, l[idx], vb[idx], vd[idx])
            icurve = self._curve(id_grid, l[idx], vb[idx], vd[idx])
            ok = np.isfinite(curve) & (icurve > floor)
            if not ok.any():
                continue
            first = np.argmax(ok)
            peak = first + int(np.nanargmax(np.where(ok[first:], curve[first:], -np.inf)))
            # From the peak upward in VGS, gm/Id falls monotonically.
            seg_g = curve[peak:]
            seg_v = self.vgs[peak:]
            good = np.isfinite(seg_g)
            seg_g, seg_v = seg_g[good], seg_v[good]
            if len(seg_g) < 2 or not (seg_g[-1] <= g[idx] <= seg_g[0]):
                continue  # out of reach at this bias
            # np.interp wants increasing x; enforce monotonic order.
            seg_g = np.minimum.accumulate(seg_g)
            out[idx] = np.interp(g[idx], seg_g[::-1], seg_v[::-1])
        return out[()] if out.ndim == 0 else out

    def lookup(self, expr: str, L: ArrayLike, VDS: ArrayLike, VSB: ArrayLike = 0.0,
               VGS: Optional[ArrayLike] = None, GM_ID: Optional[ArrayLike] = None):
        """Read ``expr`` at a bias point (``VGS=``) or an inversion level (``GM_ID=``).

        Inputs broadcast against each other, so passing an array for one of
        them returns an array. Points that cannot be reached (for example a
        gm/Id above the weak-inversion limit) come back as NaN.
        """
        if (VGS is None) == (GM_ID is None):
            raise TypeError("Give exactly one of VGS= or GM_ID=")
        if GM_ID is not None:
            VGS = self.vgs_for(GM_ID, L, VDS, VSB)
        grid = self._grid_expr(expr)
        v, l, vd, vb = np.broadcast_arrays(*(np.asarray(x, float) for x in (VGS, L, VDS, VSB)))
        out = np.full(v.shape, np.nan)
        for idx in np.ndindex(v.shape):
            if not np.isfinite(v[idx]):
                continue
            if v[idx] < self.vgs[0] - 1e-9 or v[idx] > self.vgs[-1] + 1e-9:
                raise ValueError(f"VGS={v[idx]} is outside the table range")
            curve = self._curve(grid, l[idx], vb[idx], vd[idx])
            ok = np.isfinite(curve)
            out[idx] = np.interp(v[idx], self.vgs[ok], curve[ok])
        return out[()] if out.ndim == 0 else out
