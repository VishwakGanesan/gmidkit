// gm/Id lookups on a gmidkit table. This is a port of LUT and size() in
// src/gmidkit/lut.py and size.py; tests/test_dashboard.py checks that they agree.
(function (root) {
  "use strict";

  const ID_FLOOR = 1e-10; // as _ID_FLOOR in lut.py

  async function decode(file) {
    const zipped = Uint8Array.from(atob(file.data), c => c.charCodeAt(0));
    const stream = new Blob([zipped]).stream().pipeThrough(new DecompressionStream("gzip"));
    const bytes = new Uint8Array(await new Response(stream).arrayBuffer());
    const { L, vsb, vds, vgs } = file.axes;
    const n = L.length * vsb.length * vds.length * vgs.length;
    const p = {};
    file.params.forEach((name, k) => {
      const at = k * 4 * n, bits = new Uint32Array(n);
      for (let i = 0; i < n; i++) {
        bits[i] = bytes[at + i] | bytes[at + n + i] << 8 |
          bytes[at + 2 * n + i] << 16 | bytes[at + 3 * n + i] << 24;
      }
      p[name] = new Float32Array(bits.buffer);
    });
    let idMax = 0;
    for (const x of p.id) if (x > idMax) idMax = x;
    return { meta: file.meta, axes: file.axes, W: file.meta.W || 1, p, idMax };
  }

  const EXPR = {
    ID: (p, i) => p.id[i],
    GM_ID: (p, i) => p.gm[i] / p.id[i],
    GM_GDS: (p, i) => p.gm[i] / p.gds[i],
    FT: (p, i) => p.gm[i] / (2 * Math.PI * p.cgg[i]),
    FOM: (p, i) => p.gm[i] / p.id[i] * p.gm[i] / (2 * Math.PI * p.cgg[i]),
    ID_W: (p, i, W) => p.id[i] / W,
    CGG: (p, i) => p.cgg[i],
    CGS: (p, i) => p.cgs[i],
    CGD: (p, i) => p.cgd[i],
    CDD: (p, i) => p.cdd[i],
    VTH: (p, i) => p.vth[i],
    VDSAT: (p, i) => p.vdsat[i],
  };

  function weights(axis, value) {
    if (axis.length === 1) return [[0, 1]];
    let i = 0;
    while (i < axis.length - 2 && axis[i + 1] < value) i++;
    const t = Math.min(1, Math.max(0, (value - axis[i]) / (axis[i + 1] - axis[i])));
    return [[i, 1 - t], [i + 1, t]].filter(w => w[1] > 0);
  }

  // Values of expr along the whole VGS axis at one (L, VSB, VDS).
  function curve(t, expr, L, vsb, vds) {
    const a = t.axes, nD = a.vds.length, nG = a.vgs.length, nB = a.vsb.length;
    const f = EXPR[expr], out = new Float64Array(nG);
    for (const [i, wi] of weights(a.L, L)) {
      for (const [j, wj] of weights(a.vsb, vsb)) {
        for (const [k, wk] of weights(a.vds, vds)) {
          const base = ((i * nB + j) * nD + k) * nG, w = wi * wj * wk;
          for (let g = 0; g < nG; g++) out[g] += w * f(t.p, base + g, t.W);
        }
      }
    }
    return out;
  }

  // np.interp over the finite points of y. x rises with index.
  function interp(at, x, y) {
    let last = -1;
    for (let i = 0; i < x.length; i++) {
      if (!Number.isFinite(y[i])) continue;
      if (x[i] >= at) {
        if (last < 0) return y[i];
        return y[last] + (y[i] - y[last]) * (at - x[last]) / (x[i] - x[last]);
      }
      last = i;
    }
    return last < 0 ? NaN : y[last];
  }

  // The usable part of the gm/Id curve: from its weak-inversion peak upward in VGS.
  function inversion(t, L, vsb, vds) {
    const gmid = curve(t, "GM_ID", L, vsb, vds), id = curve(t, "ID", L, vsb, vds);
    const floor = ID_FLOOR * t.idMax;
    let peak = -1;
    for (let g = 0; g < gmid.length; g++) {
      if (id[g] > floor && Number.isFinite(gmid[g]) && (peak < 0 || gmid[g] > gmid[peak])) peak = g;
    }
    const v = [], y = [], at = [];
    for (let g = Math.max(peak, 0); peak >= 0 && g < gmid.length; g++) {
      if (!Number.isFinite(gmid[g])) continue;
      v.push(t.axes.vgs[g]);
      y.push(y.length ? Math.min(y[y.length - 1], gmid[g]) : gmid[g]);
      at.push(g);
    }
    return { vgs: v, gmid: y, at };
  }

  function vgsFor(inv, gmid) {
    const { vgs, gmid: y } = inv, n = y.length;
    if (n < 2 || gmid > y[0] || gmid < y[n - 1]) return NaN;
    for (let i = n - 1; i > 0; i--) {
      if (y[i - 1] >= gmid) {
        return y[i - 1] === y[i] ? vgs[i]
          : vgs[i] + (vgs[i - 1] - vgs[i]) * (gmid - y[i]) / (y[i - 1] - y[i]);
      }
    }
    return vgs[0];
  }

  // Lookup of several expressions at a gm/Id. Unreachable points come back as NaN.
  function at(t, exprs, { gmid, L, vds, vsb }) {
    const inv = inversion(t, L, vsb, vds), vgs = vgsFor(inv, gmid), out = { VGS: vgs };
    for (const e of exprs) {
      out[e] = Number.isNaN(vgs) ? NaN : interp(vgs, t.axes.vgs, curve(t, e, L, vsb, vds));
    }
    return out;
  }

  // Same result as size() in size.py. Give gm or id. Null when gm/Id is out of reach.
  function size(t, q) {
    const r = at(t, ["ID_W", "GM_GDS", "FT", "VTH", "VDSAT", "CGG", "CGS", "CGD", "CDD"], q);
    if (Number.isNaN(r.VGS)) return null;
    const id = q.id === undefined ? q.gm / q.gmid : q.id, gm = q.gmid * id;
    const W = id / r.ID_W, scale = W / t.W;
    return {
      W, L: q.L, id, gm, gds: gm / r.GM_GDS, gain: r.GM_GDS, ft: r.FT, vgs: r.VGS, vth: r.VTH,
      vdsat: r.VDSAT, cgg: r.CGG * scale, cgs: r.CGS * scale, cgd: r.CGD * scale, cdd: r.CDD * scale,
    };
  }

  // Same rows as choose_L() in size.py.
  function chooseL(t, { gmid, vds, vsb, gainMin, ftMin }) {
    return t.axes.L.map(L => {
      const r = at(t, ["GM_GDS", "FT", "ID_W"], { gmid, L, vds, vsb });
      const ok = Number.isFinite(r.GM_GDS) && !(gainMin > r.GM_GDS) && !(ftMin > r.FT);
      return { L, gain: r.GM_GDS, ft: r.FT, idw: r.ID_W, ok };
    });
  }

  const api = { decode, curve, inversion, vgsFor, at, size, chooseL };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.gmidkit = api;
})(typeof self !== "undefined" ? self : this);
