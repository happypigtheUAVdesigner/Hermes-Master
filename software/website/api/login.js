import { json, fail, route, isAdmin, adminConfigured, passwordMatches, sessionCookie, clearCookie, readJson } from '../lib/http.js';

export const GET = route(async (req) => json({ admin: isAdmin(req), configured: adminConfigured() }));

export const POST = route(async (req) => {
  if (!adminConfigured()) return fail(503, 'ADMIN_PASSWORD is not set on the server');
  const { password } = await readJson(req, 10_000);
  if (!passwordMatches(password)) {
    await new Promise((r) => setTimeout(r, 800)); // slow down guessing
    return fail(401, 'Wrong password');
  }
  return json({ admin: true }, 200, { 'Set-Cookie': sessionCookie(req) });
});

export const DELETE = route(async () => json({ admin: false }, 200, { 'Set-Cookie': clearCookie() }));
