// Schema v2 → v3 migration: angles converted exactly once, mass renamed, provenance attached.
const test = require('node:test');
const assert = require('node:assert/strict');
const { M, DEG, near } = require('./helpers.js');
const { Schema } = M;
const baseline = require('./fixtures/baseline_v2.json');
const NOW = '2026-09-19T00:00:00.000Z';

test('v2 is detected and migrated to schema 3 without mutating the input', () => {
  const v2 = JSON.parse(JSON.stringify(baseline.state));
  const before = JSON.stringify(v2);
  const r = Schema.migrate(v2, NOW);
  assert.equal(JSON.stringify(v2), before, 'input object untouched');
  assert.equal(r.from, 2);
  assert.equal(r.state.schema, 3);
  assert.equal(r.state.meta.migratedFrom, 2);
  assert.equal(r.state.meta.anglesInRadians, true);
  assert.equal('version' in r.state, false);
});

test('every stored v2 angle is converted from degrees to radians', () => {
  const v2 = baseline.state;
  const r = Schema.migrate(v2, NOW).state;
  const angles = Object.keys(v2.inputs).filter(k => Schema.V2_ANGLE_IDS.includes(k));
  assert.ok(angles.length >= 5, 'fixture contains angle inputs: ' + angles.join(','));
  for (const k of angles) near(r.inputs[k].value, v2.inputs[k] * DEG, 1e-15, k);
  near(r.inputs.sweep_LE.value, 25 * DEG, 1e-15);
  near(r.inputs.phi_turn.value, 60 * DEG, 1e-15);
});

test('angles, including user overrides of derived angles and rates, convert exactly once', () => {
  const v2 = { version: 2, inputs: { sweep_LE: 30, alpha_V: 1.5, w_turn: 90, b: 0.4 }, units: {}, components: [], cases: [], activeCase: 'x', layout: { clearance: 0.005 } };
  const once = Schema.migrate(v2, NOW).state;
  near(once.inputs.sweep_LE.value, 30 * DEG, 1e-15);
  near(once.inputs.alpha_V.value, 1.5 * DEG, 1e-15);
  near(once.inputs.w_turn.value, 90 * DEG, 1e-15);
  near(once.inputs.b.value, 0.4, 0, 'non-angle unchanged');
  // Re-migrating a v3 project (e.g. re-importing an exported file) must not convert again.
  const twice = Schema.migrate(JSON.parse(JSON.stringify(once)), NOW).state;
  const thrice = Schema.migrate(JSON.parse(JSON.stringify(twice)), NOW).state;
  for (const k of ['sweep_LE', 'alpha_V', 'w_turn', 'b']) {
    assert.equal(twice.inputs[k].value, once.inputs[k].value, k);
    assert.equal(thrice.inputs[k].value, once.inputs[k].value, k);
  }
});

test('a file carrying both schema:3 and a stale version:2 is treated as v3 (no second conversion)', () => {
  const v3 = Schema.migrate({ version: 2, inputs: { sweep_LE: 25 }, components: [], cases: [], activeCase: 'a', layout: {} }, NOW).state;
  const odd = Object.assign({}, v3, { version: 2 });
  near(Schema.migrate(odd, NOW).state.inputs.sweep_LE.value, 25 * DEG, 1e-15);
});

test('v2 mass "m" becomes the MTOW requirement; provenance attached; spreadsheet values keep their source', () => {
  const r = Schema.migrate(baseline.state, NOW).state;
  assert.equal(r.inputs.m, undefined);
  near(r.inputs.m_mtow.value, 3.5, 0);
  assert.equal(r.inputs.m_mtow.status, 'specified');
  assert.equal(r.inputs.FSA.status, 'manufacturer', 'unchanged default keeps default provenance');
  assert.equal(r.inputs.P_shaft_max.status, 'assumed', 'user/suggested value becomes assumed');
  assert.match(r.inputs.P_shaft_max.source, /migrated/);
  assert.equal(r.analysis.massBasis, 'mtow');
  assert.equal(r.analysis.npBodyCorrection, false);
  assert.ok(r.components.every(c => c.status && typeof c.source === 'string'));
  assert.equal(r.components.length, baseline.state.components.length);
  assert.deepEqual(r.cases.map(c => c.id), baseline.state.cases.map(c => c.id));
});

test('unsupported and non-project data raise a structured migration error', () => {
  assert.throws(() => Schema.migrate({ version: 1, inputs: {} }), e => e.code === 'E_SCHEMA_UNSUPPORTED' && /version 1/.test(e.message));
  assert.throws(() => Schema.migrate({ hello: 'world' }), e => e.code === 'E_SCHEMA_UNSUPPORTED');
  assert.throws(() => Schema.migrate(null), e => e.code === 'E_SCHEMA_UNSUPPORTED');
});

test('older projects gain inputs introduced by later models exactly once, with a change note', () => {
  const r = Schema.migrate(baseline.state, NOW);
  assert.equal(r.state.inputs.V_cell_nom.value, 3.7);
  assert.equal(r.state.inputs.V_cell_nom.status, 'manufacturer');
  assert.equal(r.state.inputs.N_p.value, 1);
  assert.ok(r.changes.some(c => /V_cell_nom added/.test(c)));
  assert.equal(r.state.inputs.V_cell_load, undefined);
  const again = Schema.migrate(JSON.parse(JSON.stringify(r.state)), NOW);
  assert.equal(again.changes.length, 0, 'nothing re-added on the next load');
  // A user who deletes an input in the current model does not get it back.
  const s = JSON.parse(JSON.stringify(r.state)); delete s.inputs.N_p;
  assert.equal(Schema.migrate(s, NOW).state.inputs.N_p, undefined);
});
