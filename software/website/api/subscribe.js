import { addSubscriber, listSubscribers, removeSubscriber } from '../lib/store.js';
import { json, fail, requireAdmin, readJson, route } from '../lib/http.js';

const EMAIL = /^[^\s@]{1,64}@[^\s@]{1,253}\.[^\s@]{2,}$/;

// Public: merch "notify me" sign-up.
export const POST = route(async (req) => {
  const { email, website } = await readJson(req, 10_000);
  if (website) return json({ ok: true }); // honeypot field filled → bot
  const e = String(email || '').trim().toLowerCase();
  if (!EMAIL.test(e) || e.length > 254) return fail(400, 'Enter a valid email');
  await addSubscriber(e);
  return json({ ok: true });
});

// Admin: list and remove.
export const GET = route(async (req) => {
  const denied = requireAdmin(req);
  if (denied) return denied;
  return json({ subscribers: (await listSubscribers()).map(({ email, at }) => ({ email, at })) });
});

export const DELETE = route(async (req) => {
  const denied = requireAdmin(req);
  if (denied) return denied;
  const { email } = await readJson(req, 10_000);
  return json({ removed: await removeSubscriber(String(email || '').trim().toLowerCase()) });
});
