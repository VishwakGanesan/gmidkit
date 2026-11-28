"""Standard gm/Id design charts (needs matplotlib)."""

from __future__ import annotations

from typing import Optional, Sequence

import numpy as np

from .lut import LUT

CHARTS = {
    "id_w": ("ID_W", "ID/W (A/um)", True),
    "gain": ("GM_GDS", "gm/gds (V/V)", True),
    "ft": ("FT", "fT (Hz)", True),
    "fom": ("FOM", "gm/Id * fT (Hz/V)", False),
}


def design_charts(lut: LUT, VDS: float, VSB: float = 0.0, L: Optional[Sequence[float]] = None,
                  gm_id=None, path: Optional[str] = None):
    """Four-panel chart of ID/W, gm/gds, fT and gm/Id*fT versus gm/Id, one curve per L."""
    import matplotlib
    if path:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    L = list(lut.L if L is None else L)
    gm_id = np.linspace(3, 28, 120) if gm_id is None else np.asarray(gm_id)
    fig, axes = plt.subplots(2, 2, figsize=(10, 7.5), constrained_layout=True)
    for ax, (key, (expr, label, logy)) in zip(axes.flat, CHARTS.items()):
        for l in L:
            y = lut.lookup(expr, L=l, VDS=VDS, VSB=VSB, GM_ID=gm_id)
            ax.plot(gm_id, y, label=f"L={l:g} um")
        ax.set_xlabel("gm/Id (1/V)")
        ax.set_ylabel(label)
        if logy:
            ax.set_yscale("log")
        ax.grid(True, which="both", alpha=0.3)
    axes.flat[0].legend(fontsize=8)
    dev = lut.meta.get("device", "")
    fig.suptitle(f"{dev}  |VDS|={VDS:g} V  |VSB|={VSB:g} V  T={lut.meta.get('temp', 27)} C")
    if path:
        fig.savefig(path, dpi=150)
        plt.close(fig)
    return fig


def gmid_vs_vgs(lut: LUT, VDS: float, VSB: float = 0.0, L=None, path: Optional[str] = None):
    """gm/Id and ID/W versus |VGS| for each L."""
    import matplotlib
    if path:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    L = list(lut.L if L is None else L)
    v = lut.vgs[1:]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 4), constrained_layout=True)
    for l in L:
        a1.plot(v, lut.lookup("GM_ID", L=l, VDS=VDS, VSB=VSB, VGS=v), label=f"L={l:g} um")
        a2.semilogy(v, lut.lookup("ID_W", L=l, VDS=VDS, VSB=VSB, VGS=v))
    a1.set(xlabel="|VGS| (V)", ylabel="gm/Id (1/V)")
    a2.set(xlabel="|VGS| (V)", ylabel="ID/W (A/um)")
    for a in (a1, a2):
        a.grid(True, which="both", alpha=0.3)
    a1.legend(fontsize=8)
    if path:
        fig.savefig(path, dpi=150)
        plt.close(fig)
    return fig
