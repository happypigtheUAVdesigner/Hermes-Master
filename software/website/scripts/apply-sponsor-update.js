// One-off (23 Oct 2026): sponsor wall becomes "Current sponsors" with a Bambu Lab banner; empty slots hidden;
// Stage 1 note no longer mentions the (removed) tracker marker.
// Funding is untouched (raised stays $0 until a source is marked committed/received in /admin).
//   node scripts/apply-sponsor-update.js <EXPECT>      (add BLOB_READ_WRITE_TOKEN=… for production)
import { getContent, saveContent } from '../lib/store.js';
import { normalize } from '../lib/validate.js';
import { SEED } from '../lib/seed.js';

const EXPECT = process.argv[2];
const { content, version } = await getContent();
if (!EXPECT || version !== EXPECT) { console.error(`Live version is ${version}, expected ${EXPECT}. Not touching it.`); process.exit(1); }
const c = normalize(content);
c.headings.sponsors = SEED.headings.sponsors;
c.sponsors.slots = 0;
if (!c.sponsors.list.some((s) => /bambu/i.test(s.name))) c.sponsors.list.unshift(structuredClone(SEED.sponsors.list[0]));
for (const s of c.sponsors.list) if (/bambu/i.test(s.name) && !s.desc) s.desc = SEED.sponsors.list[0].desc;   // keep your own logo/link
const h = c.funding.stages.find((st) => st.key === 'hermes'), hs = SEED.funding.stages.find((st) => st.key === 'hermes');
if (h && /marker/i.test(h.note)) h.note = hs.note;                 // budget shows targets only now
const raised = c.funding.sources.filter((s) => s.status === 'committed' || s.status === 'received').reduce((a, s) => a + s.amount, 0);
const v = await saveContent(normalize(c));
console.log(`Saved version ${v} (was ${version}): Current sponsors -> ${c.sponsors.list.map((s) => s.name).join(', ')}; open slots hidden; raised stays $${raised}`);
