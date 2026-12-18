// One-off update from "Talaria PDF Overview.pdf" (22 Oct 2026): Stage 1 funding ($10,547, $5,500 ask),
// Perseus released after the June 2028 checkpoint, roadmap dates + Perseus P1-P4, Hermes 0.0 / Hermes B
// (in that order), Spearhead 3.0 specs, the Software + Detection section, mission wording, and a Milestone 1
// post. No partner names and no mention of university professors.
// Only the fields below change. Refuses to run unless the live version is EXPECT. Undo via History.
//   node scripts/apply-overview-update.js <EXPECT>      (add BLOB_READ_WRITE_TOKEN=… for production)
import { getContent, saveContent } from '../lib/store.js';
import { normalize } from '../lib/validate.js';
import { SEED } from '../lib/seed.js';

const EXPECT = process.argv[2];
const { content, version } = await getContent();
if (!EXPECT || version !== EXPECT) { console.error(`Live version is ${version}, expected ${EXPECT}. Not touching it.`); process.exit(1); }
const c = normalize(content), S = structuredClone(SEED), log = [];

// Mission
c.mission.heading = S.mission.heading;
const mp = (n) => c.mission.phases.find((p) => p.name === n), sp = (n) => S.mission.phases.find((p) => p.name === n);
if (mp('HERMES')) mp('HERMES').body = sp('HERMES').body;
if (mp('PERSEUS')) Object.assign(mp('PERSEUS'), { body: sp('PERSEUS').body, stats: sp('PERSEUS').stats });
log.push('mission: heading, Hermes and Perseus text, Perseus engine');

// Funding (sources untouched)
c.funding.intro = S.funding.intro;
for (const st of c.funding.stages) {
  const d = S.funding.stages.find((x) => x.key === st.key);
  if (!d) continue;
  if (st.key === 'hermes') Object.assign(st, { target: d.target, minimum: d.minimum, minimumLabel: d.minimumLabel, note: d.note });
  else st.note = d.note;
}
log.push('funding: Stage 1 target $10,547 with the $5,500 ask marked; Perseus after the June 2028 checkpoint');

// Prototypes: first two become Hermes 0.0, Hermes B (overview order); Spearhead 3.0 specs
const keep = c.prototypes.filter((p) => !/^(TALARIA B|TALARIA 0\.0|MANTA|BLENDED WING)/.test(p.short));
const sh3 = keep.find((p) => /SPEARHEAD 3\.0/.test(p.name));
if (sh3) sh3.specs = S.prototypes.find((p) => /SPEARHEAD 3\.0/.test(p.name)).specs;
c.prototypes = [S.prototypes[0], S.prototypes[1], ...keep];
log.push('prototypes: Hermes 0.0, Hermes B, then ' + keep.map((p) => p.short).join(', '));

// Roadmap: everything from the fit check onwards follows the overview
const from = c.phases.findIndex((p) => p.label === 'FIT CHECK'), sFrom = S.phases.findIndex((p) => p.label === 'FIT CHECK');
if (from >= 0) { c.phases = [...c.phases.slice(0, from), ...S.phases.slice(sFrom)]; c.currentPhase = from; log.push(`roadmap: ${S.phases.length - sFrom} steps from the fit check (Perseus split into P1-P4)`); }

// Posts
for (const [id, title] of [['s1', 'Hermes B: Manta'], ['s2', 'Hermes 0.0: blended wing body']]) { const p = c.posts.find((x) => x.id === id); if (p) p.title = title; }
if (!c.posts.some((p) => p.id === 's7')) { c.posts.unshift(S.posts.find((p) => p.id === 's7')); log.push('post added: Milestone 1 fit-check airframe'); }

// Software + Detection section
if (!content.software) { c.software = S.software; log.push('section added: Software + Detection'); }

const out = normalize(c);
const bad = JSON.stringify(out).match(/[^"]{0,40}(professor|universit|silverpond|vytera)[^"]{0,20}/gi);
if (bad) { console.error('Refusing: still mentions', bad); process.exit(1); }
const v = await saveContent(out);
console.log(`Saved version ${v} (was ${version}):`); log.forEach((l) => console.log('  ' + l));
