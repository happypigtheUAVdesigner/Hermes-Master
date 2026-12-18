// One-off: records results of the v2 model (commit f18ec05) for the migration regression test.
// Scenario: default v2 state + every suggestion accepted + seeded layout + filled blank masses.
const path = require('path');
const js = f => path.join(__dirname, '..', '..', 'web', 'js', f);
globalThis.EDF = require(js('edf.js')); globalThis.Aero = require(js('aero.js'));
const Model = require(js('model.js')), Engine = require(js('engine.js')), D = require(js('defaults.js')), CG = require(js('cg.js'));
const st = D.state();
for (const v of Model.VARS) if (v.sug && st.inputs[v.id] === undefined) st.inputs[v.id] = v.sug[0];
let r = Engine.run(st);
CG.seed(st.components, 'final', r.res.val, st.cases[0]);
for (const c of st.components) if (c.mass == null) c.mass = /Payload/.test(c.name) ? 0.15 : 0.02;
st.cases[0].battMin = 0.44;
r = Engine.run(st);
const out = {};
for (const [k, x] of Object.entries(r.res.val)) if (typeof x === 'number' && isFinite(x)) out[k] = x;
process.stdout.write(JSON.stringify({ note: 'v2 results, commit f18ec05', state: st, results: out }, null, 1));
