import numpy as np
import pytest

from gmidkit import LUT
from gmidkit.lut import PARAMS


def synthetic_lut(W=5.0):
    """A smooth EKV-style table so tests run without ngspice or a PDK."""
    L = np.array([0.15, 0.5, 1.0, 2.0])
    vsb = np.array([0.0, 0.4])
    vds = np.round(np.arange(0, 73) * 0.025, 9)
    vgs = np.round(np.arange(0, 181) * 0.01, 9)
    Lg, Bg, Dg, Gg = np.meshgrid(L, vsb, vds, vgs, indexing="ij")
    n, ut = 1.3, 0.02585
    vt = 0.45 + 0.15 * (np.sqrt(0.7 + Bg) - np.sqrt(0.7)) + 0.03 / Lg
    ispec = 2 * n * 300e-4 * 8.6e-3 * ut ** 2 * W / Lg  # 2 n mu Cox UT^2 W/L
    x = (Gg - vt) / (2 * n * ut)
    f = np.log1p(np.exp(x)) ** 2
    lam = 0.08 / Lg
    sat = np.tanh(Dg / 0.08) * (1 + lam * Dg)
    i_d = ispec * f * sat
    dvg = vgs[1] - vgs[0]
    dvd = vds[1] - vds[0]
    gm = np.gradient(i_d, dvg, axis=3)
    gds = np.gradient(i_d, dvd, axis=2)
    cox = 8.6e-3  # F/m^2
    cgg = cox * W * 1e-6 * Lg * 1e-6 * (0.2 + 0.47 / (1 + np.exp(-x))) + 2 * 0.25e-15 * W
    data = dict(id=i_d, gm=gm, gds=np.maximum(gds, 1e-15), gmbs=0.2 * gm, cgg=cgg,
                cgs=0.8 * cgg, cgd=0.05 * cgg, cdd=0.1 * cgg, vth=vt,
                vdsat=np.full_like(vt, 0.1), capbd=np.full_like(vt, 1e-15),
                capbs=np.full_like(vt, 1e-15))
    assert set(data) == set(PARAMS)
    return LUT(L=L, vsb=vsb, vds=vds, vgs=vgs, data=data,
               meta=dict(device="synthetic", polarity="n", W=W, temp=27))


@pytest.fixture
def lut():
    return synthetic_lut()


@pytest.fixture
def lut_file(lut, tmp_path):
    p = tmp_path / "syn.npz"
    lut.save(p)
    return p
