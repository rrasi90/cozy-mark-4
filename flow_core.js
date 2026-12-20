// ===========================================================================
// COZY Mk IV — potential-flow core (model-only, NOT CFD)
// ---------------------------------------------------------------------------
// Body frame: x = fuselage station aft (ft), y = up (ft), z = starboard (ft).
// Freestream speed is normalized to 1.  Model:
//   * 3D vortex-lattice method (VLM) with horseshoe vortices on the main wing,
//     ailerons, canard, elevators, winglets and split rudders
//   * slender-body source line along the fuselage/canopy for displacement
//   * pusher-propeller slipstream (axial jet + swirl) when the prop is spinning
//   * local nosewheel-steering wake (suppressed when the nose gear is retracted)
// The linear system is re-solved on every parameter change; the velocity
// field is evaluated directly (streamlines) or from a coarse precomputed
// grid with trilinear interpolation (smoke particles).
// ===========================================================================
function createCozyFlow(geom) {
  const D2R = Math.PI / 180;
  const INV4PI = 1 / (4 * Math.PI);
  const ref = geom.ref;
  const a0Wing = geom.alpha0_deg.e1230;      // deg (negative) zero-lift angle
  const a0Canard = geom.alpha0_deg.r1145ms;

  // ---------------------------------------------------------------- helpers
  const wingSecs = geom.wing.sections;
  function wingStation(y) {
    if (y <= wingSecs[0][0]) return { le: wingSecs[0][1], c: wingSecs[0][2], tw: wingSecs[0][3] };
    for (let i = 0; i < wingSecs.length - 1; i++) {
      const a = wingSecs[i], b = wingSecs[i + 1];
      if (y <= b[0]) {
        const t = (y - a[0]) / (b[0] - a[0]);
        return { le: a[1] + t * (b[1] - a[1]), c: a[2] + t * (b[2] - a[2]), tw: a[3] + t * (b[3] - a[3]) };
      }
    }
    const l = wingSecs[wingSecs.length - 1];
    return { le: l[1], c: l[2], tw: l[3] };
  }

  // Quarter-chord of the true mean aerodynamic chord (from the wing planform).
  // (flight_conditions.json stores the wing root LE in x_mac_le_ft, so compute
  // the real MAC LE here for the moment reference.)
  let xRef = ref.x_mac_le_ft + 0.25 * ref.mac_ft;
  let macPlan = ref.mac_ft;
  {
    let Sw = 0, Mc = 0, Mle = 0;
    for (let i = 0; i < wingSecs.length - 1; i++) {
      const a = wingSecs[i], b = wingSecs[i + 1];
      const dy = b[0] - a[0];
      const c0 = a[2], c1 = b[2], l0 = a[1], l1 = b[1];
      Sw += 0.5 * (c0 + c1) * dy;
      Mc += dy * (c0 * c0 + c0 * c1 + c1 * c1) / 3;
      Mle += dy * (2 * l0 * c0 + l0 * c1 + l1 * c0 + 2 * l1 * c1) / 6;
    }
    if (Sw > 1) {
      macPlan = Mc / Sw;
      xRef = Mle / Sw + 0.25 * macPlan;
    }
  }
  const yRef = geom.wing.z_ft;

  // Winglet geometry (matches build_aircraft_html.py winglet_ring)
  const wg = geom.winglets;
  const cantRad = wg.inward_cant_deg * D2R;
  const toeRad = wg.toe_in_deg * D2R;
  const geomSpan = wg.height_ft / Math.cos(cantRad);
  const leDxTotal = wg.aft_station_ft - wg.root_x_ft - wg.root_chord_ft * wg.taper;

  function wingletPoint(u, fx, sgn) {
    const ch = wg.root_chord_ft * (1 + (wg.taper - 1) * u);
    const sLen = u * geomSpan;
    const leX = wg.root_x_ft + u * leDxTotal;
    const baseY = sgn * (wg.root_y_ft - sLen * Math.sin(cantRad)); // starboard
    const baseZ = wg.root_z_ft + sLen * Math.cos(cantRad);         // up
    const ct = Math.cos(toeRad), st = Math.sin(toeRad);
    const cc = Math.cos(cantRad), sc = Math.sin(cantRad);
    const lx = fx * ch;
    const rx = lx * ct;
    const rn = -lx * st;
    // body frame: x aft, y up = wz, z starboard = wy
    return [leX + rx, baseZ - rn * sc, baseY - sgn * rn * cc];
  }

  // --------------------------------------------------------------- panels
  // Panel: {surf, kind, side, A, B, ctrl, n, chord, span, mid, area, defl}
  function addHorizontal(out, cfg) {
    // cfg: {surf, kind, side, ya, yb, f0, f1, station(y)->{le,c,tw}, zUp, alpha0, wingDelta, deflect}
    // The lifting surface is pivoted at the quarter chord (f = 0.25) like the mesh;
    // a control surface (f0 > 0) rotates about its hinge at f0.
    const sgn = cfg.side;
    const ym = 0.5 * (cfg.ya + cfg.yb);
    const st = cfg.station(ym);
    const twGeo = st.tw + cfg.wingDelta + cfg.deflect;      // + = LE up / TE down
    const twEff = twGeo - cfg.alpha0;                         // zero-lift reference line
    const n = [Math.sin(twEff * D2R), Math.cos(twEff * D2R), 0];
    const fq = cfg.f0 + 0.25 * (cfg.f1 - cfg.f0);
    const fcp = cfg.f0 + 0.75 * (cfg.f1 - cfg.f0);
    const fm = 0.5 * (cfg.f0 + cfg.f1);
    const mk = (y, fx) => {
      const s = cfg.station(y);
      const tw0 = s.tw + cfg.wingDelta;
      const twD = tw0 + cfg.deflect;
      // point on the undeflected chord line through the quarter-chord pivot
      const qx = s.le + 0.25 * s.c;
      const t0 = [Math.cos(tw0 * D2R), -Math.sin(tw0 * D2R), 0];
      const tD = [Math.cos(twD * D2R), -Math.sin(twD * D2R), 0];
      // hinge at f0 on the undeflected chord line, then deflected offset beyond it
      const hx = qx + (cfg.f0 - 0.25) * s.c * t0[0];
      const hy = cfg.zUp + (cfg.f0 - 0.25) * s.c * t0[1];
      const d = (fx - cfg.f0) * s.c;
      return [hx + d * tD[0], hy + d * tD[1], sgn * y];
    };
    const qa = mk(cfg.ya, fq), qb = mk(cfg.yb, fq);
    // bound vortex direction: V∞=+X, V×dl=+n(up) => dl = -Z always
    const dl = [0, 0, -1];
    const dir = (qb[0] - qa[0]) * dl[0] + (qb[1] - qa[1]) * dl[1] + (qb[2] - qa[2]) * dl[2];
    const A = dir >= 0 ? qa : qb;
    const B = dir >= 0 ? qb : qa;
    const ctrl = mk(ym, fcp);
    const mid = mk(ym, fm);
    const chord = (cfg.f1 - cfg.f0) * st.c;
    out.push({
      surf: cfg.surf, kind: cfg.kind, side: sgn,
      A, B, ctrl, n,
      chord, span: Math.abs(cfg.yb - cfg.ya), area: chord * Math.abs(cfg.yb - cfg.ya),
      mid, defl: cfg.deflect,
    });
  }

  function addWinglet(out, cfg) {
    // cfg: {kind, side, ua, ub, f0, f1, deflect}   (deflect = rudder angle, right-hand about spanOut)
    const sgn = cfg.side;
    const um = 0.5 * (cfg.ua + cfg.ub);
    const ct = Math.cos(toeRad), st = Math.sin(toeRad);
    const cc = Math.cos(cantRad), sc = Math.sin(cantRad);
    const chordBase = [ct, st * sc, sgn * st * cc];
    const spanOut = [0, cc, -sgn * sc];
    const dr = cfg.deflect * D2R;
    const cr = [
      spanOut[1] * chordBase[2] - spanOut[2] * chordBase[1],
      spanOut[2] * chordBase[0] - spanOut[0] * chordBase[2],
      spanOut[0] * chordBase[1] - spanOut[1] * chordBase[0],
    ];
    const cd = Math.cos(dr), sd = Math.sin(dr);
    const chordVec = [chordBase[0] * cd + cr[0] * sd, chordBase[1] * cd + cr[1] * sd, chordBase[2] * cd + cr[2] * sd];
    let n = [
      chordVec[1] * spanOut[2] - chordVec[2] * spanOut[1],
      chordVec[2] * spanOut[0] - chordVec[0] * spanOut[2],
      chordVec[0] * spanOut[1] - chordVec[1] * spanOut[0],
    ];
    const nl = Math.hypot(n[0], n[1], n[2]) || 1;
    n = [n[0] / nl, n[1] / nl, n[2] / nl];
    // cambered (upper) side faces inward: -sgn * Z
    if (n[2] * (-sgn) < 0) n = [-n[0], -n[1], -n[2]];
    // vortex direction dl = ±spanOut with (X × dl)·n > 0
    let dl = [-spanOut[0], -spanOut[1], -spanOut[2]];
    const lift = [0, -dl[2], dl[1]];
    if (lift[0] * n[0] + lift[1] * n[1] + lift[2] * n[2] < 0) dl = spanOut;
    const chordAt = (u) => wg.root_chord_ft * (1 + (wg.taper - 1) * u);
    const fq = cfg.f0 + 0.25 * (cfg.f1 - cfg.f0);
    const fcp = cfg.f0 + 0.75 * (cfg.f1 - cfg.f0);
    const fm = 0.5 * (cfg.f0 + cfg.f1);
    // rotate the part of the chord aft of the hinge (f0) about spanOut
    const point = (u, fx) => {
      const p = wingletPoint(u, fx, sgn);
      if (!dr || fx <= cfg.f0 + 1e-9) return p;
      const h = wingletPoint(u, cfg.f0, sgn);
      const vx = p[0] - h[0], vy = p[1] - h[1], vz = p[2] - h[2];
      const kxv = [spanOut[1] * vz - spanOut[2] * vy, spanOut[2] * vx - spanOut[0] * vz, spanOut[0] * vy - spanOut[1] * vx];
      const kv = spanOut[0] * vx + spanOut[1] * vy + spanOut[2] * vz;
      return [
        h[0] + vx * cd + kxv[0] * sd + spanOut[0] * kv * (1 - cd),
        h[1] + vy * cd + kxv[1] * sd + spanOut[1] * kv * (1 - cd),
        h[2] + vz * cd + kxv[2] * sd + spanOut[2] * kv * (1 - cd),
      ];
    };
    const qa = point(cfg.ua, fq), qb = point(cfg.ub, fq);
    const dot = (qb[0] - qa[0]) * dl[0] + (qb[1] - qa[1]) * dl[1] + (qb[2] - qa[2]) * dl[2];
    const A = dot >= 0 ? qa : qb;
    const B = dot >= 0 ? qb : qa;
    const ctrl = point(um, fcp);
    const mid = point(um, fm);
    const chord = (cfg.f1 - cfg.f0) * chordAt(um);
    const span = Math.abs(cfg.ub - cfg.ua) * geomSpan;
    out.push({
      surf: 'winglet', kind: cfg.kind || 'winglet', side: sgn,
      A, B, ctrl, n, chord, span, area: chord * span, mid, defl: cfg.deflect,
    });
  }

  const WING_Y = [0, 0.85, 1.7, 2.9, 4.1, 5.2, 5.69, 7.2, 8.9, 10.4, 10.91, 12.5, 14.0625];
  const AIL_Y0 = geom.wing.aileron.y_start_ft, AIL_Y1 = geom.wing.aileron.y_end_ft;
  const AIL_H = geom.wing.aileron.hinge_frac;
  const CAN_Y = [0, 0.7, 1.38, 2.7, 4.0, 5.3, 6.0, geom.canard.half_span_ft];
  const ELE_Y0 = geom.canard.elevator.y_start_ft, ELE_Y1 = geom.canard.elevator.y_end_ft;
  const ELE_H = geom.canard.elevator.hinge_frac;
  const RUD_U = [0, 0.15, 0.35, 0.55, 0.72, 0.9, 1.0];
  const RUD_U0 = geom.winglets.rudder.u_start, RUD_U1 = geom.winglets.rudder.u_end;
  const RUD_H = geom.winglets.rudder.hinge_frac;
  const canardStation = () => ({ le: geom.canard.x_ft, c: geom.canard.chord_ft, tw: geom.canard.incidence_deg });
  function inSpan(ya, yb, y0, y1) { const m = 0.5 * (ya + yb); return m > y0 && m < y1; }

  function buildPanels(st) {
    // st: { wingInc, elevDeg, ailDeg, rudDeg }
    // UI signs (match the articulated meshes):
    //   elevDeg > 0 -> elevator TE up  -> TE-down deflection = -elevDeg
    //   ailDeg  > 0 -> right aileron TE up, left TE down
    //   rudDeg  > 0 -> right split rudder only, < 0 -> left split rudder only
    const panels = [];
    const wingDelta = st.wingInc - 0.5;
    for (const sgn of [1, -1]) {
      for (let i = 0; i < WING_Y.length - 1; i++) {
        const ya = WING_Y[i], yb = WING_Y[i + 1];
        if (inSpan(ya, yb, AIL_Y0, AIL_Y1)) {
          addHorizontal(panels, {
            surf: 'wing', kind: 'wing', side: sgn, ya, yb, f0: 0, f1: AIL_H,
            station: wingStation, zUp: geom.wing.z_ft, alpha0: a0Wing, wingDelta, deflect: 0,
          });
          addHorizontal(panels, {
            surf: 'wing', kind: 'aileron', side: sgn, ya, yb, f0: AIL_H, f1: 1,
            station: wingStation, zUp: geom.wing.z_ft, alpha0: a0Wing, wingDelta,
            deflect: -st.ailDeg * sgn,
          });
        } else {
          addHorizontal(panels, {
            surf: 'wing', kind: 'wing', side: sgn, ya, yb, f0: 0, f1: 1,
            station: wingStation, zUp: geom.wing.z_ft, alpha0: a0Wing, wingDelta, deflect: 0,
          });
        }
      }
    }
    for (const sgn of [1, -1]) {
      for (let i = 0; i < CAN_Y.length - 1; i++) {
        const ya = CAN_Y[i], yb = CAN_Y[i + 1];
        if (inSpan(ya, yb, ELE_Y0, ELE_Y1)) {
          addHorizontal(panels, {
            surf: 'canard', kind: 'canard', side: sgn, ya, yb, f0: 0, f1: ELE_H,
            station: canardStation, zUp: geom.canard.z_ft, alpha0: a0Canard, wingDelta: 0, deflect: 0,
          });
          addHorizontal(panels, {
            surf: 'canard', kind: 'elevator', side: sgn, ya, yb, f0: ELE_H, f1: 1,
            station: canardStation, zUp: geom.canard.z_ft, alpha0: a0Canard, wingDelta: 0,
            deflect: -st.elevDeg,
          });
        } else {
          addHorizontal(panels, {
            surf: 'canard', kind: 'canard', side: sgn, ya, yb, f0: 0, f1: 1,
            station: canardStation, zUp: geom.canard.z_ft, alpha0: a0Canard, wingDelta: 0, deflect: 0,
          });
        }
      }
    }
    for (const sgn of [1, -1]) {
      // Split winglet rudders (matching the articulated meshes in the viewer):
      // rudDeg > 0 opens the right (starboard) rudder, < 0 opens the left (port);
      // the open surface's trailing edge moves inboard in both cases.
      const rudActive = (sgn > 0 && st.rudDeg > 0) || (sgn < 0 && st.rudDeg < 0);
      const rDefl = rudActive ? st.rudDeg : 0;
      for (let i = 0; i < RUD_U.length - 1; i++) {
        const ua = RUD_U[i], ub = RUD_U[i + 1];
        if (inSpan(ua, ub, RUD_U0, RUD_U1)) {
          addWinglet(panels, { kind: 'winglet', side: sgn, ua, ub, f0: 0, f1: RUD_H, deflect: 0 });
          addWinglet(panels, { kind: 'rudder', side: sgn, ua, ub, f0: RUD_H, f1: 1, deflect: rDefl });
        } else {
          addWinglet(panels, { kind: 'winglet', side: sgn, ua, ub, f0: 0, f1: 1, deflect: 0 });
        }
      }
    }
    return panels;
  }

  // ----------------------------------------------------------- velocity
  const CORE = 0.06;
  function segVel(px, py, pz, x1, y1, z1, x2, y2, z2, g, out) {
    const r1x = px - x1, r1y = py - y1, r1z = pz - z1;
    const r2x = px - x2, r2y = py - y2, r2z = pz - z2;
    const a = Math.sqrt(r1x * r1x + r1y * r1y + r1z * r1z + CORE * CORE);
    const b = Math.sqrt(r2x * r2x + r2y * r2y + r2z * r2z + CORE * CORE);
    const cx = r1y * r2z - r1z * r2y;
    const cy = r1z * r2x - r1x * r2z;
    const cz = r1x * r2y - r1y * r2x;
    const dot = r1x * r2x + r1y * r2y + r1z * r2z;
    let den = a * b * (a * b + dot);
    if (den < 1e-9) den = 1e-9;
    const f = g * (a + b) / den;
    out[0] += cx * f; out[1] += cy * f; out[2] += cz * f;
  }

  const LEG_LEN = 500;
  let segs = null, segsG = null, nP = 0;
  let panelsCur = null;
  let bodySrc = [];
  let propInfo = null;
  let lastState = { alphaDeg: 0, wingInc: 0.5, elevDeg: 0, ailDeg: 0, rudDeg: 0 };

  function buildBodySources() {
    const src = [];
    const body = geom.body, can = geom.canopy;
    function areaAt(x) {
      if (x < body[0][0] || x > body[body.length - 1][0]) return null;
      let bw = 0, zt = 0, zb = 0;
      for (let i = 0; i < body.length - 1; i++) {
        if (x >= body[i][0] && x <= body[i + 1][0]) {
          const t = (x - body[i][0]) / Math.max(1e-6, body[i + 1][0] - body[i][0]);
          bw = body[i][1] + t * (body[i + 1][1] - body[i][1]);
          zt = body[i][2] + t * (body[i + 1][2] - body[i][2]);
          zb = body[i][3] + t * (body[i + 1][3] - body[i][3]);
          break;
        }
      }
      let cw = 0, czt = 0;
      for (let i = 0; i < can.length - 1; i++) {
        if (x >= can[i][0] && x <= can[i + 1][0]) {
          const t = (x - can[i][0]) / Math.max(1e-6, can[i + 1][0] - can[i][0]);
          cw = can[i][1] + t * (can[i + 1][1] - can[i][1]);
          czt = can[i][2] + t * (can[i + 1][2] - can[i][2]);
          break;
        }
      }
      const aBody = Math.PI * 0.5 * bw * (zt - zb);
      let aCan = 0;
      if (czt > zt) {
        const h = czt - zt;
        aCan = 0.5 * Math.PI * 0.5 * cw * h + 0.5 * cw * h;
      }
      return { A: aBody + aCan, zc: 0.5 * (zt + zb) };
    }
    const xs = [];
    for (let x = 0.05; x <= 14.05; x += 0.28) xs.push(x);
    const areas = xs.map(areaAt);
    for (let i = 0; i < xs.length - 1; i++) {
      const A0 = areas[i], A1 = areas[i + 1];
      if (!A0 || !A1) continue;
      const q = A1.A - A0.A;
      if (Math.abs(q) < 1e-4) continue;
      src.push({ x: 0.5 * (xs[i] + xs[i + 1]), y: 0.5 * (A0.zc + A1.zc), z: 0, q });
    }
    return src;
  }

  function solve(st) {
    // st: {alphaDeg, wingInc, elevDeg, ailDeg, rudDeg}
    const prior = lastState;
    lastState = Object.assign({}, prior, st);
    const alpha = st.alphaDeg * D2R;
    const ux = Math.cos(alpha), uy = Math.sin(alpha), uz = 0;
    const panels = buildPanels(st);
    const n = panels.length;
    nP = n;
    panelsCur = panels;
    // horseshoe segments: per panel [bound A->B, leg B->downstream(+X), leg downstream->A]
    // Both trailing legs sit behind the bound vortex (+X) with opposite circulation.
    const seg = new Float64Array(n * 18);
    for (let i = 0; i < n; i++) {
      const p = panels[i];
      const o = i * 18;
      seg[o] = p.A[0]; seg[o + 1] = p.A[1]; seg[o + 2] = p.A[2];
      seg[o + 3] = p.B[0]; seg[o + 4] = p.B[1]; seg[o + 5] = p.B[2];
      seg[o + 6] = p.B[0]; seg[o + 7] = p.B[1]; seg[o + 8] = p.B[2];
      seg[o + 9] = p.B[0] + LEG_LEN; seg[o + 10] = p.B[1]; seg[o + 11] = p.B[2];
      seg[o + 12] = p.A[0] + LEG_LEN; seg[o + 13] = p.A[1]; seg[o + 14] = p.A[2];
      seg[o + 15] = p.A[0]; seg[o + 16] = p.A[1]; seg[o + 17] = p.A[2];
    }
    // influence matrix
    const M = new Float64Array(n * n);
    const rhs = new Float64Array(n);
    const tmp = [0, 0, 0];
    for (let j = 0; j < n; j++) {
      const q = panels[j].ctrl, nj = panels[j].n;
      rhs[j] = -(ux * nj[0] + uy * nj[1] + uz * nj[2]);
      for (let i = 0; i < n; i++) {
        const o = i * 18;
        tmp[0] = 0; tmp[1] = 0; tmp[2] = 0;
        for (let s = 0; s < 3; s++) {
          const k = o + s * 6;
          segVel(q[0], q[1], q[2], seg[k], seg[k + 1], seg[k + 2], seg[k + 3], seg[k + 4], seg[k + 5], INV4PI, tmp);
        }
        M[j * n + i] = tmp[0] * nj[0] + tmp[1] * nj[1] + tmp[2] * nj[2];
      }
    }
    // Gaussian elimination (partial pivoting)
    for (let k = 0; k < n; k++) {
      let piv = k, maxAbs = Math.abs(M[k * n + k]);
      for (let r = k + 1; r < n; r++) {
        const v = Math.abs(M[r * n + k]);
        if (v > maxAbs) { maxAbs = v; piv = r; }
      }
      if (maxAbs < 1e-12) continue;
      if (piv !== k) {
        for (let c = k; c < n; c++) {
          const t = M[k * n + c]; M[k * n + c] = M[piv * n + c]; M[piv * n + c] = t;
        }
        const t = rhs[k]; rhs[k] = rhs[piv]; rhs[piv] = t;
      }
      const d = M[k * n + k];
      for (let r = k + 1; r < n; r++) {
        const f = M[r * n + k] / d;
        if (f === 0) continue;
        M[r * n + k] = 0;
        for (let c = k + 1; c < n; c++) M[r * n + c] -= f * M[k * n + c];
        rhs[r] -= f * rhs[k];
      }
    }
    const gam = new Float64Array(n);
    for (let r = n - 1; r >= 0; r--) {
      let s = rhs[r];
      for (let c = r + 1; c < n; c++) s -= M[r * n + c] * gam[c];
      const d = M[r * n + r];
      gam[r] = Math.abs(d) > 1e-12 ? s / d : 0;
    }
    // forces: F = ρ Γ (V∞ × L), where L = B - A is the bound-vortex length vector
    const F = { wing: [0, 0, 0], canard: [0, 0, 0], winglet: [0, 0, 0] };
    let Fx = 0, Fy = 0, Fz = 0;
    let roll = 0, yaw = 0, pitch = 0;
    for (let i = 0; i < n; i++) {
      const p = panels[i];
      const dx = p.B[0] - p.A[0], dy = p.B[1] - p.A[1], dz = p.B[2] - p.A[2];
      const g = gam[i];
      const fx = (uy * dz - uz * dy) * g;
      const fy = (uz * dx - ux * dz) * g;
      const fz = (ux * dy - uy * dx) * g;
      p.F = [fx, fy, fz];
      p.gamma = g;
      F[p.surf][0] += fx; F[p.surf][1] += fy; F[p.surf][2] += fz;
      Fx += fx; Fy += fy; Fz += fz;
      // moment about the MAC quarter-chord at z=0, wing height
      const rx = p.mid[0] - xRef, ry = p.mid[1] - yRef, rz = p.mid[2];
      // body axes: x aft, y up, z starboard
      // torque = r x F about the MAC quarter-chord at z=0
      roll += ry * fz - rz * fy;   // about +X (aft): + = right bank
      yaw += rz * fx - rx * fz;    // about +Y (up): + = nose left
      pitch += rx * fy - ry * fx;  // about +Z (starboard): + = nose down
    }
    // q = 0.5 * rho * V^2 with rho = V = 1
    const qS = 0.5 * ref.S_ft2;
    const CL = Fy / qS;
    // induced drag: drag = -sum(F_i . v_ind at the bound-vortex midpoint)/(qS).
    // Evaluating at the bound midpoint (not the 3/4-chord control point) gives the
    // physical downwash that tilts the lift vector; the own bound segment contributes
    // zero there by symmetry, so the 2D limit has zero induced drag.
    let CDi = 0;
    for (let i = 0; i < n; i++) {
      const p = panels[i];
      const mx = 0.5 * (p.A[0] + p.B[0]), my = 0.5 * (p.A[1] + p.B[1]), mz = 0.5 * (p.A[2] + p.B[2]);
      const v = [0, 0, 0];
      for (let j = 0; j < n; j++) {
        const o = j * 18;
        for (let s = 0; s < 3; s++) {
          const k = o + s * 6;
          segVel(mx, my, mz, seg[k], seg[k + 1], seg[k + 2], seg[k + 3], seg[k + 4], seg[k + 5], gam[j] * INV4PI, v);
        }
      }
      CDi += -(p.F[0] * v[0] + p.F[1] * v[1] + p.F[2] * v[2]);
    }
    CDi /= qS;
    const res = {
      alphaDeg: st.alphaDeg,
      CL, CLwing: F.wing[1] / qS, CLcanard: F.canard[1] / qS, CLwinglet: F.winglet[1] / qS,
      CY: Fz / qS, CDi,
      // roll right positive, pitch nose-up positive, yaw right (nose to starboard) positive
      Croll: roll / (qS * ref.b_ft),
      Cm: -pitch / (qS * ref.mac_ft),
      Cn: -yaw / (qS * ref.b_ft),
      xRef, macPlan,
      force: [Fx, Fy, Fz],
      panels, gam,
    };
    // fuse segments for field evaluation
    segs = new Float64Array(n * 18);
    segsG = new Float64Array(n * 3);
    for (let i = 0; i < n; i++) {
      for (let s = 0; s < 3; s++) {
        segsG[i * 3 + s] = gam[i] * INV4PI;
        for (let c = 0; c < 6; c++) segs[i * 18 + s * 6 + c] = seg[i * 18 + s * 6 + c];
      }
    }
    bodySrc = buildBodySources();
    propInfo = {
      x: geom.prop.x_ft, y: geom.prop.z_ft, z: 0,
      R: 0.5 * geom.prop.diameter_ft, Rh: 0.5 * geom.prop.hub_diameter_ft,
    };
    return res;
  }

  function velocityBody(px, py, pz, alphaRad, opts, out) {
    const ux = Math.cos(alphaRad), uy = Math.sin(alphaRad);
    const tx = [ux, uy, 0];
    if (nP > 0 && segs) {
      for (let i = 0; i < nP; i++) {
        const o = i * 18;
        segVel(px, py, pz, segs[o], segs[o + 1], segs[o + 2], segs[o + 3], segs[o + 4], segs[o + 5], segsG[i * 3], tx);
        segVel(px, py, pz, segs[o + 6], segs[o + 7], segs[o + 8], segs[o + 9], segs[o + 10], segs[o + 11], segsG[i * 3 + 1], tx);
        segVel(px, py, pz, segs[o + 12], segs[o + 13], segs[o + 14], segs[o + 15], segs[o + 16], segs[o + 17], segsG[i * 3 + 2], tx);
      }
    }
    // slender-body sources
    for (let i = 0; i < bodySrc.length; i++) {
      const b = bodySrc[i];
      const rx = px - b.x, ry = py - b.y, rz = pz - b.z;
      const r2 = rx * rx + ry * ry + rz * rz + 0.15;
      const f = b.q * INV4PI / (r2 * Math.sqrt(r2));
      tx[0] += rx * f; tx[1] += ry * f; tx[2] += rz * f;
    }
    // pusher-prop slipstream
    if (opts && opts.propOn && propInfo) {
      const dx = px - propInfo.x;
      if (dx > -0.7) {
        const ry = py - propInfo.y, rz = pz - propInfo.z;
        const r = Math.hypot(ry, rz);
        const R = propInfo.R;
        if (r < R * 1.4) {
          const rad = 1 - Math.min(1, r / R);
          if (dx >= 0) {
            const along = Math.exp(-dx / 9.0) * (0.55 + 0.45 * Math.min(1, dx / 0.8));
            const jet = 0.95 * rad * rad;
            tx[0] += jet * along;
            const sw = 0.42 * rad * Math.exp(-dx / 5.0) * (R / Math.max(0.4, r + 0.35));
            tx[1] += -rz * sw;
            tx[2] += ry * sw;
          } else {
            tx[0] += 0.30 * rad * (1 + dx / 0.7);
          }
        }
      }
    }
    // nosewheel steering local wake — only when the nose gear is down
    if (opts && !opts.gearUp && Math.abs(opts.noseDeg) > 3) {
      const gx = geom.gear.nose_x_ft, gy = 0.55;
      const dx = px - gx;
      if (dx > 0.15 && dx < 6.5) {
        const rr = Math.hypot(py - gy, pz);
        const w = Math.exp(-dx / 1.8) * Math.exp(-(rr * rr) / 0.85);
        tx[2] += 0.6 * Math.sin(opts.noseDeg * D2R) * w;
        tx[1] -= 0.12 * Math.abs(Math.sin(opts.noseDeg * D2R)) * w;
      }
    }
    // clamp perturbation magnitude
    const dx0 = tx[0] - ux, dy0 = tx[1] - uy, dz0 = tx[2];
    const mag = Math.hypot(dx0, dy0, dz0);
    if (mag > 3.0) {
      const s = 3.0 / mag;
      tx[0] = ux + dx0 * s; tx[1] = uy + dy0 * s; tx[2] = dz0 * s;
    }
    out[0] = tx[0]; out[1] = tx[1]; out[2] = tx[2];
    return out;
  }

  // coarse body-frame grid for fast smoke advection (trilinear)
  let grid = null;
  const GRID = { x0: -16, x1: 28, nx: 23, y0: -2, y1: 11, ny: 8, z0: -17, z1: 17, nz: 12 };
  function buildGrid(opts) {
    const g = GRID;
    const data = new Float32Array(g.nx * g.ny * g.nz * 3);
    const v = [0, 0, 0];
    const aRad = lastState.alphaDeg * D2R;
    const ux = Math.cos(aRad), uy = Math.sin(aRad);
    let idx = 0;
    for (let ix = 0; ix < g.nx; ix++) {
      const x = g.x0 + (g.x1 - g.x0) * ix / (g.nx - 1);
      for (let iy = 0; iy < g.ny; iy++) {
        const y = g.y0 + (g.y1 - g.y0) * iy / (g.ny - 1);
        for (let iz = 0; iz < g.nz; iz++) {
          const z = g.z0 + (g.z1 - g.z0) * iz / (g.nz - 1);
          velocityBody(x, y, z, aRad, opts, v);
          data[idx++] = v[0] - ux;
          data[idx++] = v[1] - uy;
          data[idx++] = v[2];
        }
      }
    }
    grid = { nx: g.nx, ny: g.ny, nz: g.nz, x0: g.x0, x1: g.x1, y0: g.y0, y1: g.y1, z0: g.z0, z1: g.z1, data };
  }
  function sampleInduced(px, py, pz, out) {
    if (!grid) { out[0] = out[1] = out[2] = 0; return out; }
    const g = grid;
    let fx = (px - g.x0) / (g.x1 - g.x0) * (g.nx - 1);
    let fy = (py - g.y0) / (g.y1 - g.y0) * (g.ny - 1);
    let fz = (pz - g.z0) / (g.z1 - g.z0) * (g.nz - 1);
    if (fx < 0) fx = 0; else if (fx > g.nx - 1.001) fx = g.nx - 1.001;
    if (fy < 0) fy = 0; else if (fy > g.ny - 1.001) fy = g.ny - 1.001;
    if (fz < 0) fz = 0; else if (fz > g.nz - 1.001) fz = g.nz - 1.001;
    const ix = fx | 0, iy = fy | 0, iz = fz | 0;
    const tx = fx - ix, ty = fy - iy, tz = fz - iz;
    const D = g.data;
    const sx = g.ny * g.nz * 3, sy = g.nz * 3, sz = 3;
    const base = ix * sx + iy * sy + iz * sz;
    const o000 = base, o100 = base + sx, o010 = base + sy, o110 = base + sx + sy;
    const o001 = base + sz, o101 = base + sx + sz, o011 = base + sy + sz, o111 = base + sx + sy + sz;
    for (let c = 0; c < 3; c++) {
      const c00 = D[o000 + c] * (1 - tx) + D[o100 + c] * tx;
      const c10 = D[o010 + c] * (1 - tx) + D[o110 + c] * tx;
      const c01 = D[o001 + c] * (1 - tx) + D[o101 + c] * tx;
      const c11 = D[o011 + c] * (1 - tx) + D[o111 + c] * tx;
      const c0 = c00 * (1 - ty) + c10 * ty;
      const c1 = c01 * (1 - ty) + c11 * ty;
      out[c] = c0 * (1 - tz) + c1 * tz;
    }
    return out;
  }

  return {
    solve, velocityBody, buildGrid, sampleInduced, buildPanels,
    GRID, geom, ref,
    get panels() { return panelsCur; },
    get state() { return lastState; },
    get gridData() { return grid; },
  };
}
if (typeof module !== "undefined") module.exports = { createCozyFlow };
