"""Size a 5-transistor OTA in sky130 with gm/Id, then check it in ngspice.

    VDD ──┬──────────────┐
         M3 (diode)     M4          PMOS mirror load (pfet_01v8)
          ├──────────────┤── vout ── CL
         M1 ── vip  vin ─ M2        NMOS input pair (nfet_01v8)
          └──────┬───────┘
                 M5 ── vbn          NMOS tail (nfet_01v8)
                GND

Spec: VDD = 1.8 V, CL = 1 pF, GBW >= 20 MHz, DC gain >= 40 dB, input CM = 1.0 V.

Run from the repository root. The check at the end needs ngspice and the sky130 models:
    python examples/ota_5t.py
"""

import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from gmidkit import LUT, size, sky130
from gmidkit.size import si

HERE = Path(__file__).resolve().parent.parent
N = LUT.load(HERE / "tables/sky130_nfet_01v8_tt.npz")
P = LUT.load(HERE / "tables/sky130_pfet_01v8_tt.npz")

VDD, CL, GBW, GAIN_DB, VCM = 1.8, 1e-12, 20e6, 40.0, 1.0
GMID_IN, GMID_LOAD, GMID_TAIL = 15.0, 10.0, 10.0

# 1. Input pair gm from GBW = gm1 / (2 pi CL). Add 20 % for parasitic load.
gm1 = 1.2 * 2 * math.pi * GBW * CL
id1 = gm1 / GMID_IN

# 2. Bias point. The pair's source sits at VCM - VGS1, which sets its VSB,
#    which changes VGS1, so iterate. Both depend on L, so solve per candidate.
def design(L1, L3, L5=1.0):
    vs = 0.3
    for _ in range(10):
        vs = VCM - float(N.vgs_for(GMID_IN, L1, VDS=0.6, VSB=vs))
    vsg3 = float(P.vgs_for(GMID_LOAD, L3, VDS=0.6, VSB=0.0))
    vds1 = VDD - vsg3 - vs
    m1 = size(N, GMID_IN, L1, VDS=round(vds1, 3), VSB=round(vs, 3), ID=id1)
    m3 = size(P, GMID_LOAD, L3, VDS=round(vsg3, 3), ID=id1)
    m5 = size(N, GMID_TAIL, L5, VDS=round(vs, 3), ID=2 * id1)
    return m1, m3, m5, vs, vsg3, vds1


# 3. Try every (L1, L3) in the tables. Gain = gm1 / (gds1 + gds3). Keep the
#    designs with 20 % gain margin and pick the one with the least gate area.
target = 1.2 * 10 ** (GAIN_DB / 20)
best = None
print(f"{'L1':>5} {'L3':>5} {'gain dB':>8} {'area um2':>9}")
for L1 in N.L:
    for L3 in P.L:
        try:
            m1, m3, m5, *_ = design(float(L1), float(L3))
        except ValueError:
            continue
        g = m1.gm / (m1.gds + m3.gds)
        area = 2 * (m1.W * m1.L + m3.W * m3.L) + m5.W * m5.L
        if g >= target:
            print(f"{L1:>5g} {L3:>5g} {20 * math.log10(g):>8.1f} {area:>9.1f}")
            if best is None or area < best[0]:
                best = (area, float(L1), float(L3))
print(f"Chosen: L1 = {best[1]:g} um, L3 = {best[2]:g} um")
m1, m3, m5, vs, vsg3, vds1 = design(best[1], best[2])
gain = m1.gm / (m1.gds + m3.gds)
gbw = m1.gm / (2 * math.pi * CL)
print(f"\nBias: tail node {vs:.3f} V, |VSG3| {vsg3:.3f} V, VDS1 {vds1:.3f} V")
for name, m in (("M1/M2", m1), ("M3/M4", m3), ("M5", m5)):
    print(f"{name}: W={m.W:.2f} um L={m.L:g} um  ID={si(m.ID, 'A')}  VGS={m.vgs:.3f} V")
print(f"\nPredicted: gain {20 * math.log10(gain):.1f} dB, GBW {si(gbw, 'Hz')}")


def simulate():
    """Build the OTA netlist with the sizes above and measure gain and GBW."""
    if not shutil.which("ngspice"):
        print("ngspice not found, skipping simulation")
        return None
    try:  # the models on this machine, not the paths saved in the tables
        n_inc, p_inc = sky130("nfet_01v8").includes, sky130("pfet_01v8").includes
    except FileNotFoundError as e:
        print(f"Skipping simulation. {e}")
        return None
    inc = "\n".join(n_inc + [l for l in p_inc if l not in n_inc])
    vbn = m5.vgs
    net = f"""* 5T OTA sized by gmidkit
{inc}
vdd vdd 0 {VDD}
vbn vbn 0 {vbn:.4f}
vip vip 0 dc {VCM} ac 0.5
vin vin 0 dc {VCM} ac -0.5
xm1 x vip t 0 sky130_fd_pr__nfet_01v8 w={m1.W:.3f} l={m1.L}
xm2 out vin t 0 sky130_fd_pr__nfet_01v8 w={m1.W:.3f} l={m1.L}
xm3 x x vdd vdd sky130_fd_pr__pfet_01v8 w={m3.W:.3f} l={m3.L}
xm4 out x vdd vdd sky130_fd_pr__pfet_01v8 w={m3.W:.3f} l={m3.L}
xm5 t vbn 0 0 sky130_fd_pr__nfet_01v8 w={m5.W:.3f} l={m5.L}
cl out 0 {CL}
.control
op
print i(vdd) v(t) v(out)
ac dec 50 10 10g
let g = vdb(out)
meas ac a0 find g at=10
meas ac ugf when g=0
.endc
.end
"""
    with tempfile.TemporaryDirectory() as d:
        Path(d, ".spiceinit").write_text("set ngbehavior=hsa\nset ng_nomodcheck\n")
        Path(d, "ota.sp").write_text(net)
        out = subprocess.run(["ngspice", "-b", "ota.sp"], cwd=d, capture_output=True, text=True).stdout
    vals = {}
    for line in out.splitlines():
        parts = line.replace("=", " = ").split()
        for key in ("a0", "ugf", "i(vdd)", "v(t)", "v(out)"):
            if parts[:2] == [key, "="]:
                vals[key] = float(parts[2])
    if len(vals) < 5:
        sys.exit(f"ngspice did not finish the simulation:\n{out}")
    return vals


sim = simulate()
if sim:
    print(f"Simulated: gain {sim['a0']:.1f} dB, GBW {si(sim['ugf'], 'Hz')}, "
          f"supply current {si(-sim['i(vdd)'], 'A')} (predicted {si(2 * id1, 'A')}), "
          f"tail node {sim['v(t)']:.3f} V, vout {sim['v(out)']:.3f} V")
    ok = sim["a0"] >= GAIN_DB and sim["ugf"] >= GBW
    print("Meets spec" if ok else "Misses spec")
    sys.exit(0 if ok else 1)
