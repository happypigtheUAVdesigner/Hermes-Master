// Coerces an edited content document into the shape the site expects, so a bad save
// from the editor can't break the public page. Missing fields fall back to the seed.
import { SEED } from './seed.js';

const str = (v, max = 4000) => (typeof v === 'string' ? v : v == null ? '' : String(v)).slice(0, max);
const num = (v, d) => (Number.isFinite(Number(v)) && v !== '' ? Number(v) : d);
const arr = (v, max) => (Array.isArray(v) ? v.slice(0, max) : []);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
// Only http(s), site-relative and mailto links survive; blocks javascript: and data: URLs.
export const safeUrl = (v) => {
  const s = str(v, 2000).trim();
  return /^(https?:\/\/|\/(?!\/)|assets\/|mailto:)/i.test(s) ? s : '';
};
const pair = (p, max) => [str(arr(p, 2)[0], max), str(arr(p, 2)[1], max)];

export function normalize(input) {
  const c = obj(input);
  const site = obj(c.site), headings = obj(c.headings);
  const S = SEED.site, H = SEED.headings;
  const tags = arr(c.tags, 30).map((t) => str(t, 40).trim().toUpperCase()).filter(Boolean);
  const phases = arr(c.phases, 30).map((p) => ({ label: str(obj(p).label, 60), title: str(obj(p).title, 200), when: str(obj(p).when, 60), body: str(obj(p).body) }));
  return {
    version: 1,
    site: {
      kicker: str(site.kicker ?? S.kicker, 200),
      tagline: str(site.tagline ?? S.tagline, 400),
      heroTarget: num(site.heroTarget, S.heroTarget),
      heroTargetLabel: str(site.heroTargetLabel ?? S.heroTargetLabel, 80),
      heroRecord: num(site.heroRecord, S.heroRecord),
      heroRecordLabel: str(site.heroRecordLabel ?? S.heroRecordLabel, 80),
      heroFooter: str(site.heroFooter ?? S.heroFooter, 120),
      footerText: str(site.footerText ?? S.footerText, 200),
      instagramHandle: str(site.instagramHandle ?? S.instagramHandle, 60).replace(/^@/, '').replace(/[^\w.]/g, ''),
      instagramWidgetUrl: /^https:\/\//i.test(str(site.instagramWidgetUrl)) ? str(site.instagramWidgetUrl, 2000) : '',
      sponsorEmail: str(site.sponsorEmail ?? S.sponsorEmail, 200).trim(),
      heroModel: 'heroModel' in site ? safeUrl(site.heroModel) : S.heroModel,
    },
    headings: Object.fromEntries(Object.keys(H).map((k) => [k, str(headings[k] ?? H[k], 120)])),
    tags: tags.length ? [...new Set(tags)] : SEED.tags,
    posts: arr(c.posts, 500).map((p, i) => {
      p = obj(p);
      return { id: str(p.id, 40) || 'p' + Date.now() + i, date: str(p.date, 40), tag: str(p.tag, 40).toUpperCase(), title: str(p.title, 300), body: str(p.body, 20000), img: safeUrl(p.img) };
    }),
    prototypes: arr(c.prototypes, 12).map((p) => {
      p = obj(p);
      return {
        short: str(p.short, 60), kicker: str(p.kicker, 120), name: str(p.name, 120),
        shape: ['p1', 'p2', 'sh'].includes(p.shape) ? p.shape : '',
        model: safeUrl(p.model),
        specs: arr(p.specs, 30).map((s) => pair(s, 120)),
        note: str(p.note, 2000),
        imgs: arr(p.imgs, 12).map((m) => { const [src, alt] = pair(m, 2000); return [safeUrl(src), alt.slice(0, 200)]; }).filter(([src]) => src),
      };
    }),
    families: arr(c.families, 12).map((f) => ({ name: str(obj(f).name, 80), img: safeUrl(obj(f).img), status: str(obj(f).status, 80) })),
    currentPhase: Math.max(0, Math.min(Math.max(phases.length - 1, 0), Math.round(num(c.currentPhase, 0)))),
    phases,
    instagram: { posts: arr(obj(c.instagram).posts, 24).map((g) => ({ img: safeUrl(obj(g).img), link: safeUrl(obj(g).link) })) },
    sponsors: {
      slots: Math.max(0, Math.min(48, Math.round(num(obj(c.sponsors).slots, SEED.sponsors.slots)))),
      pitch: str(obj(c.sponsors).pitch ?? SEED.sponsors.pitch, 600),
      list: arr(obj(c.sponsors).list, 48).map((s) => ({ name: str(obj(s).name, 120), logo: safeUrl(obj(s).logo), url: safeUrl(obj(s).url), desc: str(obj(s).desc, 800) })),
    },
    mission: (() => {
      const m = 'mission' in c ? obj(c.mission) : SEED.mission;
      return {
        heading: str(m.heading, 160), intro: str(m.intro, 2000),
        phases: arr(m.phases, 6).map((p) => ({ name: str(obj(p).name, 60), kicker: str(obj(p).kicker, 120), body: str(obj(p).body, 3000), stats: arr(obj(p).stats, 8).map((x) => pair(x, 120)) })),
        points: arr(m.points, 12).map((x) => pair(x, 400)),
      };
    })(),
    challenges: (() => {
      const ch = 'challenges' in c ? obj(c.challenges) : SEED.challenges;
      return {
        heading: str(ch.heading, 160),
        list: arr(ch.list, 12).map((x) => ({ title: str(obj(x).title, 80), stat: str(obj(x).stat, 80), why: str(obj(x).why, 2000), how: arr(obj(x).how, 12).map((h) => str(h, 400)) })),
      };
    })(),
    funding: (() => {
      const f = 'funding' in c ? obj(c.funding) : SEED.funding;
      const stages = arr(f.stages, 6).map((st, i) => ({
        key: str(obj(st).key, 40).toLowerCase().replace(/[^a-z0-9-]/g, '') || 'stage' + (i + 1),
        name: str(obj(st).name, 60), kicker: str(obj(st).kicker, 120),
        target: Math.max(0, num(obj(st).target, 0)), minimum: Math.max(0, num(obj(st).minimum, 0)),
        minimumLabel: str(obj(st).minimumLabel, 60), note: str(obj(st).note, 1000),
      }));
      const keys = stages.map((st) => st.key);
      return {
        heading: str(f.heading, 160), intro: str(f.intro, 2000), cta: str(f.cta, 600),
        currency: str(f.currency || 'USD', 6).toUpperCase(),
        stages,
        sources: arr(f.sources, 200).map((x) => ({
          name: str(obj(x).name, 120), amount: Math.max(0, num(obj(x).amount, 0)),
          stage: keys.includes(obj(x).stage) ? obj(x).stage : keys[0] || '',
          status: ['applied', 'committed', 'received', 'declined'].includes(obj(x).status) ? obj(x).status : 'applied',
          date: str(obj(x).date, 40), public: !!obj(x).public,
        })),
      };
    })(),
    team: (() => {
      const t = 'team' in c ? obj(c.team) : SEED.team;
      return {
        heading: str(t.heading, 160), note: str(t.note, 1000),
        members: arr(t.members, 12).map((x) => ({ name: str(obj(x).name, 80), role: str(obj(x).role, 120), bio: str(obj(x).bio, 3000), img: safeUrl(obj(x).img) })),
      };
    })(),
    software: (() => {
      const sw = 'software' in c ? obj(c.software) : SEED.software;
      const D = SEED.software, ops = obj(sw.ops ?? D.ops), pf = obj(sw.preflight ?? D.preflight);
      return {
        heading: str(sw.heading, 160), intro: str(sw.intro, 2000),
        pipeline: arr(sw.pipeline ?? D.pipeline, 12).map((x) => str(x, 60)).filter(Boolean),
        cards: arr(sw.cards, 12).map((x) => ({ kicker: str(obj(x).kicker, 80), title: str(obj(x).title, 80), items: arr(obj(x).items, 12).map((h) => str(h, 400)) })),
        note: str(sw.note ?? D.note, 600),
        ops: { heading: str(ops.heading, 160), lead: str(ops.lead, 300), body: str(ops.body, 2000) },
        preflight: { heading: str(pf.heading, 160), body: str(pf.body, 1000), checks: arr(pf.checks, 8).map((x) => ({ kicker: str(obj(x).kicker, 40), title: str(obj(x).title, 120), text: str(obj(x).text, 400) })) },
        hardware: arr(sw.hardware ?? D.hardware, 30).map((x) => pair(x, 120)),
      };
    })(),
    gallery: (() => {
      const g = 'gallery' in c ? obj(c.gallery) : SEED.gallery;
      return {
        heading: str(g.heading, 160),
        images: arr(g.images, 60).map((m) => { const [src, alt] = pair(m, 2000); return [safeUrl(src), alt.slice(0, 200)]; }).filter(([src]) => src),
      };
    })(),
    merch: {
      title: str(obj(c.merch).title ?? SEED.merch.title, 80),
      status: str(obj(c.merch).status ?? SEED.merch.status, 80),
      blurb: str(obj(c.merch).blurb ?? SEED.merch.blurb, 600),
    },
  };
}
