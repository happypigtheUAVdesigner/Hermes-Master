// Removes one team member card from the published content by name. Everything else is kept.
// Refuses to run if the live version is not EXPECT, so newer edits can't be overwritten.
// Saves a new version (undo via History in /admin).
//   node scripts/remove-team-member.js <NAME> <EXPECTED live version>   (add BLOB_READ_WRITE_TOKEN=… for production)
import { getContent, saveContent } from '../lib/store.js';
import { normalize } from '../lib/validate.js';

const [NAME, EXPECT] = process.argv.slice(2);
if (!NAME || !EXPECT) { console.error('usage: remove-team-member.js <NAME> <EXPECTED live version>'); process.exit(1); }
const live = await getContent();
if (live.version !== EXPECT) { console.error(`Live version is ${live.version}, expected ${EXPECT}. Someone published since; not touching it.`); process.exit(1); }

const c = normalize(live.content);
const before = c.team.members.map((m) => m.name);
c.team.members = c.team.members.filter((m) => m.name.trim().toUpperCase() !== NAME.trim().toUpperCase());
if (c.team.members.length === before.length) { console.log(`No team member named ${NAME} (have: ${before.join(', ')}).`); process.exit(0); }

const v = await saveContent(normalize(c));
console.log(`Saved version ${v} (was ${live.version}). Team: ${c.team.members.map((m) => m.name).join(', ')}`);
