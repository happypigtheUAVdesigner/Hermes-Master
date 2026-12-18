// One-off (23 Oct 2026): fuller Software design tab from the PDF overview (pipeline, card timing,
// one-operator search map, pre-flight checks, onboard hardware). No partner names.
// If the live section is still the previous default it is replaced; otherwise only missing parts are added.
//   node scripts/apply-software-update.js <EXPECT>      (add BLOB_READ_WRITE_TOKEN=… for production)
import { getContent, saveContent } from '../lib/store.js';
import { normalize } from '../lib/validate.js';
import { SEED } from '../lib/seed.js';

const EXPECT = process.argv[2];
const { content, version } = await getContent();
if (!EXPECT || version !== EXPECT) { console.error(`Live version is ${version}, expected ${EXPECT}. Not touching it.`); process.exit(1); }
const c = normalize(content), D = structuredClone(SEED.software);
const old = content.software || {};
let how;
if (!content.software || old.heading === 'ONE OPERATOR. ONE MAP. WHOLE TEAM.') { c.software = D; how = 'replaced the previous default with the full section'; }
else {
  for (const k of ['pipeline', 'note', 'ops', 'preflight', 'hardware']) if (!(k in old)) c.software[k] = D[k];
  how = 'kept your text, added the new parts';
}
const out = normalize(c);
if (/silverpond|vytera|professor/i.test(JSON.stringify(out.software))) { console.error('Refusing: partner/professor mention'); process.exit(1); }
const v = await saveContent(out);
console.log(`Saved version ${v} (was ${version}): software ${how}`);
