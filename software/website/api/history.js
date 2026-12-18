import { listHistory, restoreVersion } from '../lib/store.js';
import { json, fail, requireAdmin, readJson, route } from '../lib/http.js';
import { normalize } from '../lib/validate.js';

export const GET = route(async (req) => {
  const denied = requireAdmin(req);
  if (denied) return denied;
  return json({ versions: await listHistory() });
});

// Restoring re-publishes an old version as the newest one, so it can itself be undone.
export const POST = route(async (req) => {
  const denied = requireAdmin(req);
  if (denied) return denied;
  const { id } = await readJson(req, 10_000);
  const r = await restoreVersion(String(id || ''));
  if (!r) return fail(404, 'Version not found');
  return json({ content: normalize(r.content), version: r.version });
});
