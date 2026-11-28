import numpy as np
import pytest

from gmidkit import LUT, choose_L, size


def test_roundtrip(lut, lut_file):
    back = LUT.load(lut_file)
    assert back.shape == lut.shape
    assert back.meta["device"] == "synthetic"
    np.testing.assert_allclose(back.data["gm"], lut.data["gm"])


def test_lookup_on_grid_matches_data(lut):
    i, j, k, m = 1, 1, 36, 70
    got = lut.lookup("GM", L=lut.L[i], VSB=lut.vsb[j], VDS=lut.vds[k], VGS=lut.vgs[m])
    assert got == pytest.approx(lut.data["gm"][i, j, k, m], rel=1e-12)


def test_ratio_formed_on_grid(lut):
    got = lut.lookup("GM_ID", L=0.5, VDS=0.9, VGS=0.7)
    gm = lut.lookup("GM", L=0.5, VDS=0.9, VGS=0.7)
    i_d = lut.lookup("ID", L=0.5, VDS=0.9, VGS=0.7)
    assert got == pytest.approx(gm / i_d, rel=1e-3)


def test_gmid_inverse(lut):
    target = np.array([5.0, 10.0, 15.0, 20.0])
    got = lut.lookup("GM_ID", L=1.0, VDS=0.9, GM_ID=target)
    np.testing.assert_allclose(got, target, rtol=2e-3)


def test_vgs_decreases_with_gmid(lut):
    v = lut.vgs_for(np.array([5.0, 10.0, 20.0]), L=0.5, VDS=0.9)
    assert np.all(np.diff(v) < 0)


def test_unreachable_gmid_is_nan(lut):
    assert np.isnan(lut.lookup("ID_W", L=0.5, VDS=0.9, GM_ID=80.0))


def test_interpolates_between_lengths(lut):
    a = lut.lookup("GM_GDS", L=0.5, VDS=0.9, GM_ID=12)
    b = lut.lookup("GM_GDS", L=1.0, VDS=0.9, GM_ID=12)
    mid = lut.lookup("GM_GDS", L=0.75, VDS=0.9, GM_ID=12)
    assert min(a, b) < mid < max(a, b)


def test_out_of_range_raises(lut):
    with pytest.raises(ValueError):
        lut.lookup("ID", L=10.0, VDS=0.9, VGS=0.7)
    with pytest.raises(ValueError):
        lut.lookup("ID", L=0.5, VDS=0.9, VSB=0.2, VGS=0.7) if len(lut.vsb) == 1 else \
            lut.lookup("ID", L=0.5, VDS=5.0, VGS=0.7)


def test_unknown_expression(lut):
    with pytest.raises(KeyError):
        lut.lookup("BANANA", L=0.5, VDS=0.9, VGS=0.7)


def test_needs_exactly_one_bias(lut):
    with pytest.raises(TypeError):
        lut.lookup("ID", L=0.5, VDS=0.9)
    with pytest.raises(TypeError):
        lut.lookup("ID", L=0.5, VDS=0.9, VGS=0.7, GM_ID=10)


def test_size_is_consistent(lut):
    s = size(lut, gm_id=15, L=0.5, VDS=0.9, gm=1e-3)
    assert s.ID == pytest.approx(1e-3 / 15)
    assert s.gm == pytest.approx(1e-3)
    idw = lut.lookup("ID_W", L=0.5, VDS=0.9, GM_ID=15)
    assert s.W * idw == pytest.approx(s.ID, rel=1e-9)
    assert s.gain == pytest.approx(s.gm / s.gds)
    assert s.ft == pytest.approx(lut.lookup("FT", L=0.5, VDS=0.9, GM_ID=15), rel=1e-9)
    # Cgg scales with width.
    s2 = size(lut, gm_id=15, L=0.5, VDS=0.9, gm=2e-3)
    assert s2.W == pytest.approx(2 * s.W, rel=1e-9)
    assert s2.cgg == pytest.approx(2 * s.cgg, rel=1e-9)
    assert "W / L" in str(s)


def test_size_from_current(lut):
    s = size(lut, gm_id=10, L=1.0, VDS=0.9, ID=50e-6)
    assert s.gm == pytest.approx(500e-6)


def test_choose_L(lut):
    rows = choose_L(lut, gm_id=12, VDS=0.9, gain_min=30)
    gains = [r["gain"] for r in rows]
    assert gains == sorted(gains)  # longer L, more gain
    fts = [r["ft"] for r in rows]
    assert fts == sorted(fts, reverse=True)
    assert any(r["ok"] for r in rows)
    assert all(r["ok"] == (r["gain"] >= 30) for r in rows)
