// Persistence. On Vercel (BLOB_READ_WRITE_TOKEN set) everything lives in Vercel Blob;
// locally it falls back to the .data/ folder so the site runs with no account.
//
// Content is saved as a new immutable version on every publish (content/<ms>.json),
// so CDN caching never serves a stale overwrite and old versions double as history.
import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { SEED } from './seed.js';

const KEEP_VERSIONS = 40;
const useBlob = () => !!process.env.BLOB_READ_WRITE_TOKEN;
const DATA = fileURLToPath(new URL('../.data', import.meta.url));

let blobMod;
const blob = async () => (blobMod ||= await import('@vercel/blob'));

async function listAll(prefix) {
  const { list } = await blob();
  const out = [];
  let cursor;
  do {
    const r = await list({ prefix, cursor, limit: 1000 });
    out.push(...r.blobs);
    cursor = r.hasMore ? r.cursor : undefined;
  } while (cursor);
  return out;
}

const versionId = (pathname) => pathname.replace(/^content\//, '').replace(/\.json$/, '');

/* ---------- content ---------- */

async function versions() {
  if (useBlob()) {
    const blobs = await listAll('content/');
    return blobs
      .filter((b) => /^content\/\d+\.json$/.test(b.pathname))
      .map((b) => ({ id: versionId(b.pathname), url: b.url, size: b.size }))
      .sort((a, b) => b.id.localeCompare(a.id));
  }
  const dir = path.join(DATA, 'content');
  const names = await fs.readdir(dir).catch(() => []);
  return names
    .filter((n) => /^\d+\.json$/.test(n))
    .map((n) => ({ id: versionId(n), file: path.join(dir, n) }))
    .sort((a, b) => b.id.localeCompare(a.id));
}

async function readVersion(v) {
  if (v.url) {
    const r = await fetch(v.url);
    if (!r.ok) throw new Error('Could not read content version ' + v.id);
    return r.json();
  }
  return JSON.parse(await fs.readFile(v.file, 'utf8'));
}

export async function getContent() {
  const [latest] = await versions();
  if (!latest) return { content: SEED, version: null };
  return { content: await readVersion(latest), version: latest.id };
}

export async function saveContent(content) {
  const id = String(Date.now()).padStart(13, '0');
  const body = JSON.stringify(content);
  if (useBlob()) {
    const { put, del } = await blob();
    await put(`content/${id}.json`, body, { access: 'public', contentType: 'application/json', addRandomSuffix: false, cacheControlMaxAge: 31536000 });
    const old = (await versions()).slice(KEEP_VERSIONS);
    if (old.length) await del(old.map((v) => v.url));
  } else {
    const dir = path.join(DATA, 'content');
    await fs.mkdir(dir, { recursive: true });
    await fs.writeFile(path.join(dir, id + '.json'), body);
    for (const v of (await versions()).slice(KEEP_VERSIONS)) await fs.rm(v.file, { force: true });
  }
  return id;
}

export async function listHistory() {
  return (await versions()).map((v) => ({ id: v.id, at: Number(v.id) }));
}

export async function getVersion(id) {
  const v = (await versions()).find((x) => x.id === id);
  return v ? readVersion(v) : null;
}

export async function restoreVersion(id) {
  const v = (await versions()).find((x) => x.id === id);
  if (!v) return null;
  const content = await readVersion(v);
  return { content, version: await saveContent(content) };
}

/* ---------- images ---------- */

const EXT = { 'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp', 'image/gif': 'gif', 'image/avif': 'avif' };
export const IMAGE_TYPES = Object.keys(EXT);

export async function putImage(bytes, type, name) {
  const base = (name || 'image').toLowerCase().replace(/\.[a-z0-9]+$/, '').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'image';
  const file = `${base}-${crypto.randomBytes(5).toString('hex')}.${EXT[type]}`;
  if (useBlob()) {
    const { put } = await blob();
    const r = await put(`uploads/${file}`, bytes, { access: 'public', contentType: type, addRandomSuffix: false, cacheControlMaxAge: 31536000 });
    return r.url;
  }
  const dir = path.join(DATA, 'uploads');
  await fs.mkdir(dir, { recursive: true });
  await fs.writeFile(path.join(dir, file), bytes);
  return '/uploads/' + file;
}

/* ---------- merch subscribers ---------- */
// One record per address, keyed by a hash of the address so a repeat sign-up is a no-op.
// Blob paths get a random suffix so records can't be fetched by guessing.

const subKey = (email) => crypto.createHash('sha256').update(email).digest('hex').slice(0, 24);

export async function addSubscriber(email) {
  const key = subKey(email);
  const rec = JSON.stringify({ email, at: Date.now() });
  if (useBlob()) {
    const { put } = await blob();
    if ((await listAll(`subscribers/${key}`)).length) return false;
    await put(`subscribers/${key}.json`, rec, { access: 'public', contentType: 'application/json', addRandomSuffix: true });
    return true;
  }
  const dir = path.join(DATA, 'subscribers');
  await fs.mkdir(dir, { recursive: true });
  try { await fs.writeFile(path.join(dir, key + '.json'), rec, { flag: 'wx' }); return true; } catch { return false; }
}

export async function listSubscribers() {
  let recs;
  if (useBlob()) {
    const blobs = await listAll('subscribers/');
    recs = await Promise.all(blobs.map(async (b) => ({ ...(await (await fetch(b.url)).json()), ref: b.url })));
  } else {
    const dir = path.join(DATA, 'subscribers');
    const names = await fs.readdir(dir).catch(() => []);
    recs = await Promise.all(names.map(async (n) => ({ ...JSON.parse(await fs.readFile(path.join(dir, n), 'utf8')), ref: n })));
  }
  return recs.sort((a, b) => b.at - a.at);
}

export async function removeSubscriber(email) {
  const key = subKey(email);
  if (useBlob()) {
    const { del } = await blob();
    const hits = await listAll(`subscribers/${key}`);
    if (hits.length) await del(hits.map((b) => b.url));
    return hits.length > 0;
  }
  try { await fs.rm(path.join(DATA, 'subscribers', key + '.json')); return true; } catch { return false; }
}
