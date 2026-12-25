# gmidkit

**gm/Id lookup tables and transistor sizing for the SkyWater sky130 open source PDK, built on ngspice.**

[![CI](https://github.com/VishwakGanesan/gmidkit/actions/workflows/ci.yml/badge.svg)](https://github.com/VishwakGanesan/gmidkit/actions/workflows/ci.yml)
[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/VishwakGanesan/gmidkit/blob/main/notebooks/quickstart.ipynb)

**[Open the dashboard](https://vishwakganesan.github.io/gmidkit/)** to size a transistor in your browser, with nothing to install.

[![gmidkit dashboard](https://raw.githubusercontent.com/VishwakGanesan/gmidkit/main/docs/dashboard.png)](https://vishwakganesan.github.io/gmidkit/)

The gm/Id method (Jespers & Murmann, *Systematic Design of Analog CMOS Circuits*) sizes
transistors from simulated lookup tables instead of square-law hand equations, which
stop working in short-channel and moderate-inversion devices. You pick an inversion
level (gm/Id) and a length, and read off current density, intrinsic gain, fT and
capacitance directly from the real foundry models.

Commercial flows have this built in. For open source PDKs the usual answer is a
MATLAB script or a notebook. gmidkit is a small, tested Python package and CLI:

- **Characterize** any sky130 1.8 V transistor (`nfet_01v8`, `pfet_01v8`, `nfet_01v8_lvt`,
  `pfet_01v8_lvt`, `pfet_01v8_hvt`) across L, VGS, VDS and VSB in parallel ngspice runs,
  at any corner (`tt ff ss fs sf`) and temperature.
- **Look up** any quantity at a bias point or at a gm/Id, with interpolation in all four axes.
- **Size** a device from a gm or ID target, and **choose L** against a gain or fT spec.
- **Plot** the standard design charts, or explore them in a browser **dashboard**.
- Works with an open_pdks install (`volare`) or a plain `skywater-pdk-libs-sky130_fd_pr`
  checkout, and with other PDKs through a small `Device` description.

## Install

```bash
pip install "gmidkit[plot] @ git+https://github.com/VishwakGanesan/gmidkit"
```

This needs Python 3.9+ and numpy, plus matplotlib for plots. It is enough for sizing:
prebuilt `tt`, 27 C tables for all five devices download on first use when you give a
device name such as `nfet_01v8` in place of a table file.

To simulate your own tables (other corners, temperatures or lengths) you also need
ngspice 38 or newer and the sky130 models.

```bash
sudo apt install ngspice
```

sky130 models, either way:

```bash
pip install volare && volare enable --pdk sky130 <version>   # sets up ~/.volare
# or
git clone --depth 1 https://github.com/google/skywater-pdk-libs-sky130_fd_pr
export SKY130_MODELS=$PWD/skywater-pdk-libs-sky130_fd_pr
```

## Dashboard

```bash
gmidkit dashboard                 # all prebuilt sky130 tables
gmidkit dashboard my_nfet_ss.npz  # your own tables
```

Pick the transistor, gm/Id, L, bias and a gm or ID target, and read off W, gain, fT,
voltages and capacitances. Click a curve to jump to that L and gm/Id, set a minimum gain
or fT to find the shortest L that meets it, and copy the result as a command, Python or a
SPICE line. It runs locally, and the hosted copy is the same page with the prebuilt tables.

## Command line

```console
$ gmidkit sweep nfet_01v8 -o nfet.npz --vsb 0,0.3,0.6,0.9      # 1 to 2 minutes on 4 cores

$ gmidkit size nfet_01v8 --gmid 15 --L 0.5 --vds 0.9 --gm 1m
device        nfet_01v8
W / L         22.36 um / 0.5 um
gm/Id         15 /V
ID            66.67 uA
gm            1 mS
gds           7.67 uS
gm/gds        130.4 V/V (42.3 dB)
fT            2.358 GHz
|VGS|         0.710 V
|VTH|         0.628 V
|VDSAT|       0.104 V
|VDS|, |VSB|  0.9 V, 0 V
Cgg           67.47 fF
Cgs           56.31 fF
Cgd           5.555 fF
Cdd           8.636 fF

$ gmidkit choose-l nfet_01v8 --gmid 12 --vds 0.9 --gain-min 50
  L (um)    gm/gds          fT         ID/W  meets spec
    0.15      20.8   27.92 GHz  17.99 uA/um  
    0.18      41.1   23.68 GHz  17.66 uA/um  
    0.25      53.7   12.73 GHz  12.14 uA/um  yes
    0.35      78.2   6.811 GHz  8.371 uA/um  yes
     0.5     119.2   3.532 GHz  5.771 uA/um  yes
    0.75     169.5   1.637 GHz  3.862 uA/um  yes
       1     168.8   947.5 MHz  2.919 uA/um  yes
     1.5     185.1     470 MHz  2.114 uA/um  yes
       2     195.3   279.8 MHz  1.652 uA/um  yes
       4     308.0   67.13 MHz  777.4 nA/um  yes

Shortest L that meets the spec: 0.25 um

$ gmidkit plot nfet_01v8 --vds 0.9 -o nfet_charts.png
```

![nfet_01v8 design charts](https://raw.githubusercontent.com/VishwakGanesan/gmidkit/main/docs/nfet_01v8_charts.png)

## Python

```python
from gmidkit import LUT, size, choose_L

n = LUT.load("nfet_01v8")

n.lookup("GM_GDS", L=0.5, VDS=0.9, GM_ID=15)          # intrinsic gain at gm/Id = 15
n.lookup("FT", L=0.5, VDS=0.9, GM_ID=[5, 10, 20])     # vectorized
n.lookup("ID_W", L=1.0, VDS=0.9, VSB=0.3, VGS=0.8)    # at a bias point
n.vgs_for(GM_ID=15, L=0.5, VDS=0.9)                   # the VGS that gives gm/Id = 15

m1 = size(n, gm_id=15, L=0.5, VDS=0.9, gm=1e-3)
print(m1.W, m1.ID, m1.ft, m1.cgg)
```

Expressions: base parameters `ID GM GDS GMBS CGG CGS CGD CDD VTH VDSAT CAPBD CAPBS`,
ratios `A_B` such as `GM_ID`, `GM_GDS`, `GM_CGG`, per-width `A_W` such as `ID_W`, and
`FT` (gm / 2 pi Cgg), `VA` (Id / gds) and `FOM` (gm/Id times fT). Ratios are formed on
the simulation grid before interpolation. All voltages and currents are magnitudes,
so NMOS and PMOS tables read the same way.

## Worked example: a 5-transistor OTA

[`examples/ota_5t.py`](https://github.com/VishwakGanesan/gmidkit/blob/main/examples/ota_5t.py) sizes an NMOS-input 5T OTA for 20 MHz GBW
into 1 pF with 40 dB gain. It iterates the tail-node voltage to account for body effect,
searches every (L1, L3) pair for the smallest gate area that meets gain with margin, then
builds the netlist and checks it in ngspice. Prediction and simulation agree within
1 dB of gain and 3 % of GBW:

```text
Chosen: L1 = 4 um, L3 = 0.75 um

Bias: tail node 0.284 V, |VSG3| 1.162 V, VDS1 0.354 V
M1/M2: W=22.79 um L=4 um  ID=10.05 uA  VGS=0.717 V
M3/M4: W=6.45 um L=0.75 um  ID=10.05 uA  VGS=1.162 V
M5: W=4.79 um L=1 um  ID=20.11 uA  VGS=0.768 V

Predicted: gain 42.7 dB, GBW 24 MHz
Simulated: gain 43.4 dB, GBW 23.59 MHz, supply current 20.12 uA (predicted 20.11 uA), tail node 0.289 V, vout 0.632 V
Meets spec
```

## How it works

For each L, gmidkit writes one ngspice deck that holds the source at ground and runs
a nested DC sweep of VGS and VDS for each VSB, saving the BSIM4 operating point
(`@m.xm1.msky130_fd_pr__nfet_01v8[gm]` and so on). PMOS biases are negated. Runs for
different L go in parallel.

Two details matter for correct numbers:

- **Overlap capacitance.** ngspice reports only the intrinsic BSIM4 capacitances in
  `cgg`, `cgs` and `cgd`. gmidkit reads `cgso` and `cgdo` for the model bin in use and adds
  them, so Cgg and fT match an AC simulation (checked: 16.50 fF from the table against
  16.52 fF from `ac` for a 5/0.5 um nfet at VGS = VDS = 0.9 V). `CDD` also includes the
  drain junction capacitance at AD = AS = 0, so add your layout's diffusion cap.
- **Binning.** sky130 models are binned in W and L. Tables use a 5 um reference width,
  which is inside every bin, and ID/W and C/W scale linearly from there. Very narrow
  devices (W < 1 um) deviate from this; sweep at your W if you use them.

Interpolation is multilinear in (L, VSB, VDS) and linear in VGS. Linear interpolation
in L is reasonable between nearby lengths, but for final sizing use an L that is in
the table.

## Other PDKs

Only sky130 is tested so far. Any ngspice-compatible PDK should work by describing the
device yourself; this GF180MCU sketch shows the shape (paths and names are illustrative):

```python
from gmidkit import Device, characterize

dev = Device(name="nfet_03v3", polarity="n", model="nfet_03v3",
             includes=['.lib "/path/gf180mcu/sm141064.ngspice" typical'],
             instance="xm1 {d} {g} {s} {b} {model} w={w}u l={l}u")
lut = characterize(dev, L=[0.28, 0.5, 1, 2], vgs_max=3.3, vds_max=3.3)
```

## Tests

```bash
git clone https://github.com/VishwakGanesan/gmidkit && cd gmidkit && pip install -e ".[dev]"
pytest                                        # synthetic tables, no PDK needed
SKY130_MODELS=/path/to/sky130_fd_pr pytest    # also runs real sky130 sweeps
```

## License

Apache-2.0, the same as the SkyWater PDK.
