// Shared test helpers. Core modules are loaded through require(); no globals are needed.
const assert = require('node:assert/strict');
const path = require('path');
const js = f => path.join(__dirname, '..', 'web', 'js', f);
const M = {
  Tolerances: require(js('tolerances.js')),
  Units: require(js('units.js')),
  Provenance: require(js('provenance.js')),
  Validation: require(js('validation.js')),
  EDF: require(js('edf.js')),
  Aero: require(js('aero.js')),
  Model: require(js('model.js')),
  Solver: require(js('solver.js')),
  CG: require(js('cg.js')),
  Defaults: require(js('defaults.js')),
  Schema: require(js('schema.js')),
  Persistence: require(js('persistence.js')),
  Engine: require(js('engine.js')),
  ConstraintCalc: require(js('calc/constraint.js')),
  PolarCalc: require(js('calc/polar.js')),
  VnCalc: require(js('calc/vn.js')),
  SensitivityCalc: require(js('calc/sensitivity.js')),
};
const DEG = Math.PI / 180;

function near(a, b, tol, msg) {
  assert.ok(Number.isFinite(a) && Math.abs(a - b) <= tol, `${msg || ''} ${a} vs ${b} (tol ${tol})`);
}

/** Default v3 state with every suggestion accepted (as "assumed" inputs), plus optional overrides {id: SI}. */
function suggestedState(extra) {
  const st = M.Defaults.state('2026-09-19T00:00:00.000Z');
  for (const v of M.Model.VARS) if (v.sug && st.inputs[v.id] === undefined) st.inputs[v.id] = M.Provenance.record(v.sug[0]);
  for (const [k, x] of Object.entries(extra || {})) st.inputs[k] = M.Provenance.record(x);
  return st;
}

/** suggestedState + seeded layout + blank masses filled, like the v2 baseline scenario. */
function laidOutState(extra) {
  const st = suggestedState(extra);
  const r = M.Engine.run(st);
  M.CG.seed(st.components, 'final', r.res.val, st.cases[0]);
  for (const c of st.components) if (c.mass == null) c.mass = /Payload/.test(c.name) ? 0.15 : 0.02;
  st.cases[0].battMin = 0.44;
  return st;
}

/** In-memory storage adapter; `failBackup` makes backup() throw. */
function memStore(text, failBackup) {
  const s = { text, backups: [], writes: [] };
  return {
    s,
    read: () => s.text,
    write: t => { s.writes.push(t); s.text = t; },
    backup: (t, label) => { if (failBackup) throw new Error('disk full'); s.backups.push({ t, label }); return `mem://backup/${label}`; },
  };
}

module.exports = { M, DEG, near, suggestedState, laidOutState, memStore };
