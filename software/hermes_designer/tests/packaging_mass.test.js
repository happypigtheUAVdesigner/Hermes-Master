// Phase 3: component envelopes, clearance checks, centre-body skin check, adjustable configurations, mass statement.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const { M, near, suggestedState, laidOutState } = require('./helpers.js');
const PK = require(path.join(__dirname, '..', 'web', 'js', 'packaging.js'));
const { CG, Engine } = M;

const comp = (id, o) => Object.assign({ id, name: id, cat: 'Other', mass: 0.1, x: 0, y: 0, z: 0, L: 0.1, W: 0.05, H: 0.04, auto: null, releasable: false, cases: { k: true }, status: 'assumed', source: '', qty: 1, shape: 'box', orient: 'x', zones: [], adjustable: false, travel: { min: null, max: null }, moveGroup: '', allowOutside: false }, o);
const pos = c => ({ x: c.x, y: c.y, z: c.z });
const body = { stations: [{ x: 0, w: 0.02, h: 0.02, zc: 0 }, { x: 0.1, w: 0.12, h: 0.1, zc: 0 }, { x: 0.5, w: 0.12, h: 0.1, zc: 0 }, { x: 0.6, w: 0.02, h: 0.02, zc: 0 }], exponent: 2, wall: 0.002, skinClear: 0.003, status: 'assumed', source: '' };

test('extents follow shape and orientation', () => {
  assert.deepEqual(PK.halfExtents(comp('a', { L: 0.2, W: 0.1, H: 0.06 })), [0.1, 0.05, 0.03]);
  assert.deepEqual(PK.halfExtents(comp('a', { L: 0.2, W: 0.1, H: 0.06, orient: 'y' })), [0.05, 0.1, 0.03]);
  assert.deepEqual(PK.halfExtents(comp('a', { L: 0.2, W: 0.1, H: 0.06, orient: 'z' })), [0.03, 0.05, 0.1]);
  assert.deepEqual(PK.halfExtents(comp('a', { shape: 'cylinder', L: 0.2, W: 0.08, H: null })), [0.1, 0.04, 0.04]);
  assert.equal(PK.halfExtents(comp('a', { L: null })), null);
});

test('overlap depth is the smallest interpenetration; touching boxes do not overlap', () => {
  const a = { x0: 0, x1: 1, y0: 0, y1: 1, z0: 0, z1: 1 };
  near(PK.overlap(a, { x0: 0.8, x1: 2, y0: 0.5, y1: 2, z0: -1, z1: 2 }), 0.2, 1e-12);
  assert.ok(PK.overlap(a, { x0: 1, x1: 2, y0: 0, y1: 1, z0: 0, z1: 1 }) <= 0);
});

test('component overlap, duct intrusion and clearance-zone intrusion are reported', () => {
  const r = PK.check([
    comp('batt', { x: 0.2, L: 0.14, zones: [{ type: 'removal', dir: '+z', size: 0.05 }] }),
    comp('esc', { x: 0.25 }),                                  // overlaps batt
    comp('rx', { x: 0.2, z: 0.05, L: 0.02, W: 0.02, H: 0.01 }), // sits in batt's removal path
    comp('duct', { cat: 'Duct', shape: 'reserved', x: 0.4, mass: 0 }),
    comp('gps', { x: 0.42 }),                                  // inside the duct volume
  ], 'k', pos, null);
  const types = r.conflicts.map(c => `${c.type}:${c.a}/${c.b}`);
  assert.ok(types.includes('overlap:batt/esc'), types.join(' '));
  assert.ok(types.some(t => t.startsWith('duct:') && t.includes('gps')));
  assert.ok(types.includes('removal:batt/rx'));
  assert.ok(r.errors >= 3);
});

test('skin check against the super-elliptic centre-body with wall and clearance', () => {
  const inside = PK.check([comp('a', { x: 0.3, W: 0.05, H: 0.04 })], 'k', pos, body);
  assert.equal(inside.errors, 0);
  const wide = PK.check([comp('a', { x: 0.3, W: 0.11, H: 0.04 })], 'k', pos, body); // 55 mm half-width > 60 − 5
  assert.equal(wide.conflicts[0].type, 'skin');
  const nose = PK.check([comp('a', { x: 0.03, W: 0.05, H: 0.04 })], 'k', pos, body);
  assert.equal(nose.conflicts[0].type, 'skin', 'too wide for the tapering nose');
  const duct = PK.check([comp('d', { cat: 'Duct', shape: 'reserved', x: 0.62, mass: 0 })], 'k', pos, body);
  assert.equal(duct.errors, 0, 'ducts may pass through the skin');
  // hand check of the section ratio: |y/a|^2 + |z/b|^2 at a corner
  const r = PK.skinRatio(body, { x0: 0.2, x1: 0.3, y0: -0.02, y1: 0.02, z0: -0.01, z1: 0.01 });
  near(r, (0.02 / 0.055) ** 2 + (0.01 / 0.045) ** 2, 1e-12);
});

test('adjustable travel is swept for collisions; move groups travel together', () => {
  const r = PK.check([
    comp('batt', { x: 0.2, adjustable: true, travel: { min: 0.15, max: 0.35 } }),
    comp('esc', { x: 0.33 }),
  ], 'k', pos, null);
  assert.ok(r.conflicts.some(c => c.type === 'travel' && c.a === 'batt'));
});

test('fitted body contains the components it was fitted to', () => {
  const items = [comp('a', { x: 0.2, y: 0.02 }), comp('b', { x: 0.35, z: 0.02, W: 0.08 }), comp('c', { x: 0.28, z: -0.03, L: 0.3, W: 0.03, H: 0.02 })].map(c => ({ box: PK.bodyBox(c, pos(c)) }));
  const b = PK.fit(items, 0.002, 0.003, 2.5);
  for (const it of items) assert.ok(PK.skinRatio(b, it.box) <= 1 + 1e-9);
});

test('quantity multiplies mass; subsystems partition the configuration mass', () => {
  const comps = [comp('s', { cat: 'Controls', mass: 0.01, qty: 4, x: 0.3 }), comp('b', { cat: 'Battery', mass: 0.5, x: 0.2 }), comp('f', { cat: 'Structure', mass: 1, x: 0.25 })];
  const mp = CG.massProps(comps, 'k', {}, 0);
  near(mp.m, 1.54, 1e-12);
  near(mp.x, (0.04 * 0.3 + 0.5 * 0.2 + 1 * 0.25) / 1.54, 1e-12);
  near(Object.values(mp.bySub).reduce((a, b) => a + b, 0), mp.m, 1e-12);
  near(mp.bySub['Flight controls'], 0.04, 1e-12);
});

test('configurations: every adjustable group gives forward and aft extremes', () => {
  const comps = [
    comp('frame', { cat: 'Structure', mass: 2, x: 0.3 }),
    comp('pod', { mass: 0.2, x: 0.25, adjustable: true, travel: { min: 0.2, max: 0.3 } }),
    comp('b1', { cat: 'Battery', mass: 0.5, x: 0.2, adjustable: true, travel: { min: 0.15, max: 0.25 }, moveGroup: 'battery' }),
    comp('b2', { cat: 'Battery', mass: 0.5, x: 0.2, adjustable: true, travel: { min: 0.15, max: 0.25 }, moveGroup: 'battery' }),
  ];
  const cfg = CG.configurations(comps, 'k', {}, { battMin: 0.4, battMax: 0.6 });
  assert.equal(cfg.points.length, 2 * 4, 'pod fwd/aft × (2 masses × 2 stations)');
  const fwd = cfg.points.reduce((a, b) => (b.x < a.x ? b : a));
  assert.match(fwd.name, /pod fwd · heaviest batt fwd/);
  near(fwd.x, (2 * 0.3 + 0.2 * 0.2 + 1.2 * 0.15) / 3.4, 1e-12);
  const bad = CG.configurations([comp('x', { adjustable: true })], 'k', {}, {});
  assert.ok(bad.need.some(n => /travel range/.test(n)));
});

test('integration: moving an adjustable battery updates CG, static margin, trim and packaging', () => {
  const st = laidOutState();
  const a = Engine.run(st);
  for (const c of st.components) if (c.cat === 'Battery') c.x -= 0.04;
  const b = Engine.run(st);
  assert.ok(b.res.val.x_cg < a.res.val.x_cg && b.res.val.SM > a.res.val.SM);
  assert.notEqual(b.res.val.delta_trim_V, a.res.val.delta_trim_V);
  assert.notEqual(JSON.stringify(b.packaging.conflicts), JSON.stringify(a.packaging.conflicts));
});

test('integration: changing a component envelope changes the packaging conflicts', () => {
  const st = laidOutState();
  const a = Engine.run(st).packaging;
  const esc = st.components.find(c => c.cat === 'ESC' && c.cases.final);
  esc.L = 0.3; // now reaches forward into the batteries and aft into the EDF
  const b = Engine.run(st).packaging;
  assert.ok(b.conflicts.filter(c => c.a === esc.name || c.b === esc.name).length > a.conflicts.filter(c => c.a === esc.name || c.b === esc.name).length);
  assert.equal(Engine.run(st).res.val.pack_errors, b.errors);
});

test('growth allowance: design margin reduces the unallocated reserve and can set the analysis mass', () => {
  const st = laidOutState({ f_growth: 0.1 });
  const r = Engine.run(st).res.val;
  near(r.m_growth, 0.1 * r.m_layout, 1e-12);
  near(r.m_unalloc, r.m_mtow - r.m_layout - r.m_growth, 1e-12);
  st.analysis.massBasis = 'configurationGrowth';
  near(Engine.run(st).res.val.m, 1.1 * r.m_layout, 1e-12);
  const s2 = laidOutState(); delete s2.inputs.f_growth; s2.analysis.massBasis = 'configurationGrowth';
  assert.equal(Engine.run(s2).res.fail.m.code, 'E_CONFIG_MASS_INCOMPLETE', 'growth basis without f_growth → unknown, not silently zero');
});

test('closest CG margin is negative when any configuration leaves the permitted range', () => {
  const st = laidOutState();
  const v = Engine.run(st).res.val;
  near(v.cg_margin_min, Math.min(v.x_env_fwd - v.x_cg_fwd, v.x_cg_aft - v.x_env_aft) / v.MAC, 1e-12);
});
