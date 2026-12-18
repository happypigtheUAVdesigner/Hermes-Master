# Talaria website

Public site for Talaria, my project building Hermes (Phase 1, the EDF record aircraft) and Perseus (Phase 2, turbojet search and rescue).

Live: https://talaria-uav.vercel.app (Vercel project `talaria-uav`). Always deploy from this folder.

| Link | Who | What |
|---|---|---|
| `https://talaria-uav.vercel.app/` | everyone | The public site |
| `https://talaria-uav.vercel.app/admin` | you | Developer page: edit posts, hero numbers, prototypes, families, timeline, Instagram, sponsors, merch text; see merch sign-ups; restore old versions |

The developer page is protected by `ADMIN_PASSWORD`. Edits are saved as a draft in the browser until you press **Publish** (or ⌘/Ctrl+S); the live site picks them up within a few seconds.

## Run locally

```bash
npm install
npm run dev
```

Open http://localhost:3417 and http://localhost:3417/admin. The local password is in `.env.local`. Local data (published versions, uploads, sign-ups) goes in `.data/`.

## Deploy to Vercel

1. `vercel login`, then from this folder: `vercel link` (creates the project).
2. Storage: in the Vercel dashboard → project → **Storage** → **Create** → **Blob**, connect it to the project. This adds `BLOB_READ_WRITE_TOKEN` automatically.
3. Password: project → **Settings → Environment Variables** → add `ADMIN_PASSWORD` (Production). Use a long, unique password.
4. `npm run deploy` (runs `vercel deploy --prod`).

Changing `ADMIN_PASSWORD` later signs out every open developer session.

## Layout

```
public/            static site (index.html = public, admin.html = developer)
  js/site.js       renders the public page from /api/content
  js/admin.js      the editor
  js/hermes-fx.js  3D drone + planform animations (from the design, unchanged)
  assets/          images, logo, spearhead.stl
api/               Vercel functions: content, login, upload, subscribe, history
lib/seed.js        original content from the design (used until the first publish)
lib/validate.js    cleans every save so a bad edit can't break the public page
lib/store.js       Vercel Blob storage (falls back to .data/ locally)
dev-server.js      local stand-in for Vercel
```
