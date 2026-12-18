// One-off update to the published content (13 Oct 2026): Talaria hero + design-update post,
// 3D prototype models, and the wording changes. Only touches the fields below; everything
// else edited in /admin is kept. Safe to run twice. Saves a new version (undo via History).
//   local:      node scripts/apply-content-update.js
//   production: BLOB_READ_WRITE_TOKEN=… node scripts/apply-content-update.js
import { getContent, saveContent } from '../lib/store.js';
import { normalize } from '../lib/validate.js';
import { SEED, TALARIA_VS_SPEARHEAD } from '../lib/seed.js';

const { content, version } = await getContent();
const c = normalize(content);
const log = [];

const intro = c.mission.intro.replace(/\bstudent-built\s+/i, '');
if (intro !== c.mission.intro) { c.mission.intro = intro; log.push('mission intro: removed "student-built"'); }

const note = c.team.note.replace(/After we pitched Hermes at the Singapore Institute of Technology,[^.]*\.\s*/i, '');
if (note !== c.team.note) { c.team.note = note; log.push('team note: removed the SIT sentence'); }

if (/SPEARHEAD/i.test(c.site.heroFooter)) { c.site.heroFooter = SEED.site.heroFooter; log.push('hero caption -> ' + c.site.heroFooter); }
if (!c.site.heroModel || /spearhead/i.test(c.site.heroModel)) { c.site.heroModel = SEED.site.heroModel; log.push('hero model -> Talaria'); }

const MODELS = [[/MANTA/i, 'assets/models/manta.stl'], [/BLENDED/i, 'assets/models/bwb.stl'], [/SPEARHEAD/i, 'assets/models/spearhead.stl']];
c.prototypes.forEach((p) => {
  const m = MODELS.find(([re]) => re.test(p.name + ' ' + p.short));
  if (m && !p.model) { p.model = m[1]; log.push(`prototype ${p.name}: 3D model ${m[1]}`); }
});

if (!c.posts.some((p) => p.id === 's6')) {
  c.posts.unshift(SEED.posts.find((p) => p.id === 's6'));
  log.push('post added: Talaria 2.0: what changed from Spearhead');
} else {
  const p = c.posts.find((x) => x.id === 's6');
  if (p.body !== TALARIA_VS_SPEARHEAD) log.push('post s6 exists and was edited; left as is');
}

const left = JSON.stringify(c).match(/[^"]{0,60}student[^"]{0,60}/gi);
if (left) log.push('STILL MENTIONS "student": ' + left.join(' | '));

if (log.every((l) => l.startsWith('STILL') || l.includes('left as is'))) { console.log('Nothing to change (version ' + version + ').'); log.forEach((l) => console.log('  ' + l)); process.exit(0); }
const v = await saveContent(normalize(c));
console.log(`Saved version ${v} (was ${version}):`); log.forEach((l) => console.log('  ' + l));
