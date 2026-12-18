import { getContent, saveContent } from '../lib/store.js';
import { json, requireAdmin, readJson, route, isAdmin } from '../lib/http.js';
import { normalize } from '../lib/validate.js';

// Funding sources are a private record for the editor; the public page shows targets only.
const publicSources = () => [];

// Public read. Shared CDN cache for a few seconds keeps storage reads low; the editor
// bypasses it with ?fresh=1 (admins only).
export const GET = route(async (req) => {
  const fresh = new URL(req.url).searchParams.has('fresh') && isAdmin(req);
  const { content, version } = await getContent();
  const clean = normalize(content);
  if (!fresh) clean.funding.sources = publicSources(clean.funding.sources);
  return json({ content: clean, version }, 200,
    fresh ? {} : { 'Cache-Control': 'public, max-age=0, s-maxage=5, stale-while-revalidate=30' });
});

// Publish. `base` is the version the editor started from; if someone else saved in
// between, refuse rather than silently overwrite their changes.
export const PUT = route(async (req) => {
  const denied = requireAdmin(req);
  if (denied) return denied;
  const { content, base, force } = await readJson(req, 2_000_000);
  const current = await getContent();
  if (!force && current.version && base !== current.version)
    return json({ error: 'conflict', version: current.version }, 409);
  const clean = normalize(content);
  const version = await saveContent(clean);
  return json({ content: clean, version });
});
