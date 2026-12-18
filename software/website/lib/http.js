import crypto from 'node:crypto';

const COOKIE = 'hermes_admin';
const SESSION_DAYS = 14;

export const json = (data, status = 200, headers = {}) =>
  new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store', ...headers } });

export const fail = (status, error) => json({ error }, status);

// Sessions are HMAC-signed with a key derived from ADMIN_PASSWORD (or SESSION_SECRET),
// so changing the password signs everyone out.
function key() {
  const s = process.env.SESSION_SECRET || process.env.ADMIN_PASSWORD;
  return s ? crypto.createHash('sha256').update('hermes-session:' + s).digest() : null;
}
const sign = (payload) => crypto.createHmac('sha256', key()).update(payload).digest('base64url');
const sha = (s) => crypto.createHash('sha256').update(String(s)).digest();

export const adminConfigured = () => !!process.env.ADMIN_PASSWORD;

export function passwordMatches(pw) {
  const real = process.env.ADMIN_PASSWORD;
  if (!real || typeof pw !== 'string') return false;
  return crypto.timingSafeEqual(sha(pw), sha(real));
}

export function sessionCookie(req) {
  const exp = Date.now() + SESSION_DAYS * 864e5;
  const value = `${exp}.${sign(String(exp))}`;
  const secure = new URL(req.url).protocol === 'https:' ? '; Secure' : '';
  return `${COOKIE}=${value}; Path=/; HttpOnly; SameSite=Strict; Max-Age=${SESSION_DAYS * 86400}${secure}`;
}

export const clearCookie = () => `${COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0`;

export function isAdmin(req) {
  if (!key()) return false;
  const m = (req.headers.get('cookie') || '').match(new RegExp(`(?:^|;\\s*)${COOKIE}=([^;]+)`));
  if (!m) return false;
  const [exp, sig] = m[1].split('.');
  if (!exp || !sig || Number(exp) < Date.now()) return false;
  const want = Buffer.from(sign(exp));
  const got = Buffer.from(sig);
  return want.length === got.length && crypto.timingSafeEqual(want, got);
}

// Admin writes must be same-origin script requests: the custom header forces a CORS
// preflight for any cross-site attempt, on top of the SameSite=Strict cookie.
export function requireAdmin(req) {
  if (!isAdmin(req)) return fail(401, 'Not signed in');
  if (req.method !== 'GET' && req.headers.get('x-hermes-admin') !== '1') return fail(403, 'Missing admin header');
  return null;
}

export async function readJson(req, limit = 1_000_000) {
  const text = await req.text();
  if (text.length > limit) throw Object.assign(new Error('Body too large'), { status: 413 });
  try { return JSON.parse(text); } catch { throw Object.assign(new Error('Invalid JSON'), { status: 400 }); }
}

export const route = (fn) => async (req) => {
  try { return await fn(req); } catch (e) {
    console.error(e);
    return fail(e.status || 500, e.status ? e.message : 'Server error');
  }
};
