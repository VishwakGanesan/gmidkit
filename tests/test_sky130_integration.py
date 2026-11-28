"""Runs real ngspice on sky130 models. Skipped unless both are available.

Point PDK_ROOT (open_pdks) or SKY130_MODELS (a sky130_fd_pr checkout) at the models.
"""
import shutil

import pytest

from gmidkit import characterize, size, sky130

try:
    sky130("nfet_01v8")
    HAVE_PDK = True
except FileNotFoundError:
    HAVE_PDK = False

pytestmark = pytest.mark.skipif(not (HAVE_PDK and shutil.which("ngspice")),
                                reason="needs ngspice and sky130 models")


@pytest.mark.parametrize("dev,vth_range,idsat_range", [
    ("nfet_01v8", (0.4, 0.8), (150e-6, 600e-6)),
    ("pfet_01v8", (0.6, 1.2), (20e-6, 250e-6)),
])
def test_sky130_sanity(dev, vth_range, idsat_range):
    lut = characterize(sky130(dev), L=[0.15, 0.5], vgs_step=0.05, vds_step=0.1, jobs=2)
    vth = float(lut.lookup("VTH", L=0.5, VDS=0.9, VGS=0.9))
    assert vth_range[0] < vth < vth_range[1]
    idsat = float(lut.lookup("ID_W", L=0.15, VDS=1.8, VGS=1.8))
    assert idsat_range[0] < idsat < idsat_range[1]
    # Overlap capacitance must be included (0.05 to 0.25 fF/um per side in sky130).
    assert min(lut.meta["cgdo"]) > 1e-11
    s = size(lut, gm_id=12, L=0.5, VDS=0.9, gm=1e-3)
    assert 1 < s.W < 500 and 20 < s.gain < 1000
