// One-off rebrand of the published content (15 Oct 2026). Talaria is the project name; Hermes stays Phase 1
// and Perseus Phase 2. The old "Talaria 2.0" airframe becomes Spearhead 3.0, and the airframes follow
// the Talaria decks (Talaria B, Talaria 0.0, Spearhead 2.0, Spearhead 3.0). Instagram -> @talaria.uav.
//
// Rebuilds from BASE (a version from before the rebrand, see History in /admin) so every Hermes mention
// written in /admin is kept exactly. Refuses to run if the live version is not EXPECT, so newer edits
// can't be overwritten. Saves a new version (undo via History).
//   node scripts/apply-talaria-rebrand.js <BASE> <EXPECT>     (add BLOB_READ_WRITE_TOKEN=… for production)
import { getContent, getVersion, saveContent } from '../lib/store.js';
import { normalize } from '../lib/validate.js';
import { SEED, SPEARHEAD3 } from '../lib/seed.js';

const [BASE, EXPECT] = process.argv.slice(2);
if (!BASE || !EXPECT) { console.error('usage: apply-talaria-rebrand.js <BASE version> <EXPECTED live version>'); process.exit(1); }
const live = await getContent();
if (live.version !== EXPECT) { console.error(`Live version is ${live.version}, expected ${EXPECT}. Someone published since; not touching it.`); process.exit(1); }
const base = await getVersion(BASE);
if (!base) { console.error('Base version ' + BASE + ' not found'); process.exit(1); }

const RULES = [
  [/assets\/models\/talaria\.stl/g, 'assets/models/spearhead3.stl'],
  [/assets\/(renders|project)\/talaria-/g, 'assets/$1/spearhead3-'],
  [/Talaria 2\.0/g, 'Spearhead 3.0'], [/TALARIA 2\.0/g, 'SPEARHEAD 3.0'],
];
const walk = (v, k) => {
  if (typeof v === 'string') return k === 'key' || k === 'stage' ? v : RULES.reduce((s, [re, to]) => s.replace(re, to), v);
  if (Array.isArray(v)) return v.map((x) => walk(x));
  if (v && typeof v === 'object') return Object.fromEntries(Object.entries(v).map(([kk, x]) => [kk, walk(x, kk)]));
  return v;
};
const c = walk(normalize(base));
const log = [];
const swap = (obj, key, oldTest, value, label) => { if (oldTest(obj[key])) { obj[key] = value; log.push(label); } };

// Project-level text (only where it is still the old default)
c.site.instagramHandle = 'talaria.uav';
swap(c.site, 'tagline', (v) => v === 'A SINGLE-FAN, 3D-PRINTED UAV BUILT TO BEAT THE BATTERY-EDF SPEED RECORD.', SEED.site.tagline, 'tagline names Hermes');
swap(c.site, 'footerText', (v) => /^HERMES · SINGLE-EDF ANNULAR-INLET UAV/.test(v), SEED.site.footerText, 'footer -> ' + SEED.site.footerText);
swap(c.mission, 'heading', (v) => v === 'BREAK A RECORD. THEN SAVE LIVES.', SEED.mission.heading, 'mission heading');
swap(c.mission, 'intro', (v) => /^Hermes is a programme in two phases/.test(v), SEED.mission.intro, 'mission intro introduces Talaria as the project');
swap(c.headings, 'prototypes', (v) => v === 'THREE AIRFRAMES', SEED.headings.prototypes, 'prototypes heading');
swap(c.merch, 'blurb', (v) => v === 'Get notified when the first Hermes drop goes live.', SEED.merch.blurb, 'merch is Talaria merch');

const post = c.posts.find((p) => p.id === 's6');
if (post && /^Spearhead 3\.0 \(rev T1\) is the second Hermes family/.test(post.body)) {
  Object.assign(post, { title: SEED.posts[0].title, body: SEED.posts[0].body, img: SEED.posts[0].img });
  log.push('design-update post: Spearhead 3.0 vs Spearhead 2.0');
}

const P = c.prototypes, byName = (re) => P.find((p) => re.test(p.name));
const manta = byName(/^MANTA$/), bwb = byName(/^BLENDED WING BODY$/), sh2 = byName(/^SPEARHEAD 2\.0$/);
if (manta) { Object.assign(manta, { short: 'TALARIA B', name: 'TALARIA B · MANTA' }); log.push('Manta -> Talaria B'); }
if (bwb) { Object.assign(bwb, { short: 'TALARIA 0.0', name: 'TALARIA 0.0 · BLENDED WING' }); log.push('Blended wing body -> Talaria 0.0'); }
if (sh2) sh2.kicker = sh2.kicker.replace(/ · CURRENT$/, '');
if (!P.some((p) => /SPEARHEAD 3\.0/.test(p.name))) { P.push(structuredClone(SPEARHEAD3)); log.push('prototype added: Spearhead 3.0'); }
if (c.families.length && c.families.every((f) => /^(SPEARHEAD|TALARIA)$/.test(f.name))) { c.families = []; log.push('family cards removed (covered by the four airframes)'); }

const v = await saveContent(normalize(c));
console.log(`Saved version ${v}, rebuilt from ${BASE} (replaces ${EXPECT}):`); log.forEach((l) => console.log('  ' + l));
