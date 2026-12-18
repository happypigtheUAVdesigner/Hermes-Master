// Backup-before-write and recovery behaviour of the project store.
const test = require('node:test');
const assert = require('node:assert/strict');
const { M, DEG, near, memStore } = require('./helpers.js');
const { Persistence, Schema } = M;
const baseline = require('./fixtures/baseline_v2.json');
const NOW = '2026-09-19T00:00:00.000Z';

test('empty store starts a new v3 project and allows saving', () => {
  const st = memStore(null);
  const r = Persistence.load(st, NOW);
  assert.equal(r.state.schema, 3);
  assert.equal(r.persistAllowed, true);
  assert.equal(st.s.backups.length, 0);
});

test('a v2 project is backed up verbatim before migration, and nothing is written during load', () => {
  const text = JSON.stringify(baseline.state);
  const st = memStore(text);
  const r = Persistence.load(st, NOW);
  assert.equal(st.s.backups.length, 1);
  assert.equal(st.s.backups[0].t, text, 'backup is the exact original text');
  assert.equal(st.s.backups[0].label, 'schema2');
  assert.equal(st.s.writes.length, 0, 'load never writes');
  assert.equal(r.from, 2);
  assert.equal(r.persistAllowed, true);
  assert.match(r.message, /backed up to mem:\/\/backup\/schema2/);
  near(r.state.inputs.sweep_LE.value, 25 * DEG, 1e-15);
});

test('if the backup fails, the migrated project is kept in memory but saving is disabled', () => {
  const st = memStore(JSON.stringify(baseline.state), true);
  const r = Persistence.load(st, NOW);
  assert.equal(r.persistAllowed, false);
  assert.equal(r.level, 'error');
  assert.equal(r.state.schema, 3);
  assert.equal(st.s.writes.length, 0);
});

test('a v3 project loads without a backup and round-trips through serialize', () => {
  const v3 = Schema.migrate(baseline.state, NOW).state;
  const st = memStore(Persistence.serialize(v3, NOW));
  const r = Persistence.load(st, NOW);
  assert.equal(st.s.backups.length, 0);
  assert.equal(r.from, 3);
  assert.deepEqual(r.state.inputs, v3.inputs);
  assert.deepEqual(r.state.components, v3.components);
});

test('unreadable JSON is backed up and replaced by a new project, never silently lost', () => {
  const st = memStore('{ not json');
  const r = Persistence.load(st, NOW);
  assert.equal(st.s.backups[0].t, '{ not json');
  assert.equal(st.s.backups[0].label, 'unreadable');
  assert.equal(r.level, 'error');
  assert.equal(r.persistAllowed, true);
  const st2 = memStore('{ not json', true);
  assert.equal(Persistence.load(st2, NOW).persistAllowed, false, 'no backup → do not overwrite');
});

test('recovery: the backed-up v2 text re-imports to the same v3 state', () => {
  const st = memStore(JSON.stringify(baseline.state));
  const first = Persistence.load(st, NOW);
  const recovered = Persistence.importText(st.s.backups[0].t, NOW);
  assert.deepEqual(recovered.state.inputs, first.state.inputs);
  assert.equal(recovered.from, 2);
});

test('serialize stores no derived results and updates the modified timestamp', () => {
  const v3 = Schema.migrate(baseline.state, NOW).state;
  const out = JSON.parse(Persistence.serialize(v3, '2030-01-01T00:00:00.000Z'));
  assert.equal(out.project.modified, '2030-01-01T00:00:00.000Z');
  assert.deepEqual(Object.keys(out).sort(), ['activeCase', 'airfoils', 'analysis', 'cases', 'components', 'inputs', 'layout', 'meta', 'mission', 'modelVersion', 'packaging', 'planform', 'project', 'propulsion', 'requirements', 'schema', 'stability', 'structure', 'trades', 'uncertainty', 'units', 'variants']);
  assert.equal(out.inputs.V_max, undefined);
});

test('importText rejects invalid JSON with a structured error', () => {
  assert.throws(() => Persistence.importText('nope'), e => e.code === 'E_JSON');
});

test('localStore adapter keeps backups under distinct keys', () => {
  const mem = {}; const ls = { getItem: k => (k in mem ? mem[k] : null), setItem: (k, v) => { mem[k] = String(v); } };
  const store = Persistence.localStore(ls, 'k');
  ls.setItem('k', JSON.stringify(baseline.state));
  const r = Persistence.load(store, NOW);
  const keys = Object.keys(mem).filter(k => k.startsWith('k-backup-schema2-'));
  assert.equal(keys.length, 1);
  assert.equal(mem[keys[0]], JSON.stringify(baseline.state));
  assert.equal(r.persistAllowed, true);
});
