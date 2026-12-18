import { putImage, IMAGE_TYPES } from '../lib/store.js';
import { json, fail, requireAdmin, route } from '../lib/http.js';

// Raw image body (the editor resizes before sending; Vercel caps bodies at 4.5 MB).
export const POST = route(async (req) => {
  const denied = requireAdmin(req);
  if (denied) return denied;
  const type = (req.headers.get('content-type') || '').split(';')[0].trim();
  if (!IMAGE_TYPES.includes(type)) return fail(415, 'Use PNG, JPEG, WebP, GIF or AVIF');
  const bytes = Buffer.from(await req.arrayBuffer());
  if (!bytes.length) return fail(400, 'Empty file');
  if (bytes.length > 4_400_000) return fail(413, 'Image too large (max 4.4 MB)');
  const url = await putImage(bytes, type, decodeURIComponent(req.headers.get('x-filename') || ''));
  return json({ url });
});
