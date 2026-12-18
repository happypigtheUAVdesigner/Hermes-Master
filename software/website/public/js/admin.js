/* Talaria developer page: edit everything on the public site, then publish. */
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const H = { 'Content-Type': 'application/json', 'X-Hermes-Admin': '1' };

  // h('div.cls', {props}, ...children) — tiny DOM builder.
  function h(tag, props, ...kids) {
    const [name, ...cls] = tag.split('.');
    const el = document.createElement(name || 'div');
    if (cls.length) el.className = cls.join(' ');
    if (props && (typeof props !== 'object' || props instanceof Node || Array.isArray(props))) { kids.unshift(props); props = null; }
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null || v === false) continue;
      if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (k in el && k !== 'list') el[k] = v;
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const k of kids.flat(Infinity)) if (k != null && k !== false) el.append(k instanceof Node ? k : String(k));
    return el;
  }

  /* ---------- state ---------- */
  let D = null;          // draft content
  let savedJSON = '';    // last published content, serialized
  let version = null;    // version id the draft is based on
  let tab = 'posts';
  const openItems = new Set();
  let subscribers = null;
  let fundBox = null;

  const dirty = () => D && JSON.stringify(D) !== savedJSON;

  function toast(msg, err) {
    const t = $('#toast');
    t.textContent = msg; t.className = 'toast show' + (err ? ' err' : '');
    clearTimeout(toast.t); toast.t = setTimeout(() => (t.className = 'toast'), err ? 5000 : 2400);
  }

  async function api(path, opts = {}) {
    const r = await fetch(path, { credentials: 'same-origin', ...opts, headers: { ...H, ...(opts.headers || {}) } });
    const j = await r.json().catch(() => ({}));
    if (r.status === 401 && !path.startsWith('/api/login')) { showLogin('Your session expired. Sign in again.'); throw new Error('Not signed in'); }
    if (!r.ok) throw Object.assign(new Error(j.error || 'Request failed (' + r.status + ')'), { status: r.status, body: j });
    return j;
  }

  /* ---------- change tracking + preview ---------- */
  function changed() {
    const d = dirty();
    $('#publishBtn').disabled = !d;
    $('#discardBtn').disabled = !d;
    const s = $('#status');
    s.className = 'status' + (d ? ' dirty' : '');
    s.textContent = d ? '● Unpublished changes' : version ? 'All changes published' : 'Showing the original design content. Publish to save it.';
    if (!version && !d) $('#publishBtn').disabled = false;
    if (fundBox && fundBox.isConnected) fundBox.replaceChildren(...fundSummary());
    schedulePreview();
  }
  let pvT;
  function schedulePreview() { clearTimeout(pvT); pvT = setTimeout(sendPreview, 250); }
  function sendPreview() {
    const f = $('#previewFrame');
    if (!$('#preview').hidden && f.contentWindow) f.contentWindow.postMessage({ type: 'hermes-preview', content: D }, location.origin);
  }
  window.addEventListener('message', (e) => { if (e.origin === location.origin && e.data && e.data.type === 'hermes-preview-ready') sendPreview(); });

  /* ---------- form helpers ---------- */
  function input(obj, key, o = {}) {
    const el = h(o.multiline ? 'textarea' : 'input', {
      type: o.multiline ? null : o.type || 'text', value: obj[key] ?? '', placeholder: o.placeholder || '', rows: o.rows,
      className: o.display ? 'display' : '',
      oninput: (e) => { obj[key] = o.type === 'number' ? (e.target.value === '' ? '' : Number(e.target.value)) : e.target.value; o.after && o.after(e.target.value); changed(); },
    });
    if (o.multiline) el.value = obj[key] ?? '';
    return el;
  }
  const field = (label, control, o = {}) => h('label.field' + (o.wide ? '.wide' : ''), h('span', label), control, o.hint ? h('small', o.hint) : null);
  function select(obj, key, options, o = {}) {
    const el = h('select', { onchange: (e) => { obj[key] = o.number ? Number(e.target.value) : e.target.value; o.after && o.after(); changed(); } },
      options.map(([v, l]) => h('option', { value: v }, l)));
    el.value = String(obj[key] ?? '');
    return el;
  }
  const check = (obj, key, label) => h('span.check', h('input', { type: 'checkbox', checked: !!obj[key], onchange: (e) => { obj[key] = e.target.checked; changed(); } }), h('span', label));
  // Editable list of rows with ↑ ↓ ✕ and an add button.
  const rowList = (arr, row, blank, label) => [
    h('div.rows', arr.map((x, j) => h('div.row', row(x, j), arrowBtns(arr, j)))),
    h('button.btn.sm', { style: { marginTop: '8px' }, onclick: () => { arr.push(blank()); changed(); rerender(); } }, label),
  ];
  const sub = (t) => h('div.gtitle', { style: { marginTop: '22px' } }, t);
  const group = (title, ...kids) => h('div.group', title ? h('div.gtitle', title) : null, ...kids);
  const rerender = () => { const y = $('#main').scrollTop; render(); $('#main').scrollTop = y; };

  // Up / down / delete for an array element; re-renders the panel.
  function arrowBtns(arr, i, o = {}) {
    const move = (d) => (e) => { e.stopPropagation(); const [x] = arr.splice(i, 1); arr.splice(i + d, 0, x); o.moved && o.moved(i, i + d); changed(); rerender(); };
    return [
      h('button.icon', { title: 'Move up', disabled: i === 0, onclick: move(-1) }, '↑'),
      h('button.icon', { title: 'Move down', disabled: i === arr.length - 1, onclick: move(1) }, '↓'),
      h('button.icon.del', { title: 'Delete', onclick: (e) => { e.stopPropagation(); if (o.confirm && !confirm(o.confirm)) return; arr.splice(i, 1); changed(); rerender(); } }, '✕'),
    ];
  }

  /* ---------- images ---------- */
  const ALLOWED = ['image/png', 'image/jpeg', 'image/webp', 'image/gif', 'image/avif'];
  async function prepareImage(file) {
    const url = URL.createObjectURL(file);
    try {
      const img = await new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => rej(new Error('Could not read that image')); i.src = url; });
      const max = 2400, w = img.naturalWidth || 1600, hgt = img.naturalHeight || 1000;
      if (ALLOWED.includes(file.type) && file.size < 1.5e6 && Math.max(w, hgt) <= max) return file;
      if (file.type === 'image/gif' && file.size < 4e6) return file; // keep animation
      const k = Math.min(1, max / Math.max(w, hgt));
      const c = h('canvas', { width: Math.round(w * k), height: Math.round(hgt * k) });
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
      for (const q of [0.88, 0.78, 0.65]) {
        const b = await new Promise((res) => c.toBlob(res, 'image/webp', q));
        if (b && b.size < 4.2e6) return new File([b], file.name.replace(/\.\w+$/, '') + '.webp', { type: 'image/webp' });
      }
      throw new Error('Image is too large even after compressing');
    } finally { URL.revokeObjectURL(url); }
  }
  async function upload(file) {
    const f = await prepareImage(file);
    const j = await api('/api/upload', { method: 'POST', body: f, headers: { 'Content-Type': f.type, 'X-Filename': encodeURIComponent(f.name) } });
    return j.url;
  }

  function imageField(obj, key, o = {}) {
    const pv = h('div.pv');
    const show = () => { const v = obj[key]; pv.style.backgroundImage = v ? `url("${String(v).replace(/"/g, '%22')}")` : ''; pv.textContent = v ? '' : 'NO IMAGE'; };
    const txt = input(obj, key, { placeholder: o.placeholder || 'Upload, or paste an image URL', after: show });
    const file = h('input', { type: 'file', accept: 'image/*', hidden: true, onchange: async (e) => {
      const f = e.target.files[0]; e.target.value = '';
      if (!f) return;
      wrap.classList.add('busy'); pv.textContent = 'UPLOADING…'; pv.style.backgroundImage = '';
      try { obj[key] = await upload(f); txt.value = obj[key]; changed(); toast('Image uploaded'); o.after && o.after(); }
      catch (x) { toast(x.message, true); }
      finally { wrap.classList.remove('busy'); show(); }
    } });
    const wrap = h('div.img-field', pv, h('div.ctl', txt, h('div.btns',
      h('button.btn.sm', { type: 'button', onclick: () => file.click() }, 'UPLOAD'),
      h('button.btn.sm.ghost', { type: 'button', onclick: () => { obj[key] = ''; txt.value = ''; show(); changed(); o.after && o.after(); } }, 'CLEAR'),
      file)));
    show();
    return wrap;
  }

  // Collapsible card used by every list editor.
  function card(id, arr, i, head, body, o = {}) {
    const open = openItems.has(id);
    const toggle = () => { open ? openItems.delete(id) : openItems.add(id); rerender(); };
    return h('div.item' + (open ? '.open' : ''),
      h('div.item-head',
        h('button.grab', { type: 'button', onclick: toggle, title: open ? 'Collapse' : 'Edit' },
          o.thumb !== undefined ? h('span.thumb', { style: { backgroundImage: o.thumb ? `url("${String(o.thumb).replace(/"/g, '%22')}")` : '' } }) : null,
          h('span.t', h('b', head.title || 'Untitled'), h('span', head.sub || ''))),
        h('div.acts', h('button.icon', { title: open ? 'Collapse' : 'Edit', onclick: toggle }, open ? '−' : '✎'), arrowBtns(arr, i, o))),
      open ? h('div.item-body', body()) : null);
  }

  /* ---------- panels ---------- */
  const today = () => new Date().toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }).toUpperCase();

  const PANELS = {
    posts: {
      label: 'POSTS', count: () => D.posts.length,
      render: () => [
        h('h1.ptitle', 'Progress log'),
        h('p.phint', 'Updates shown in "Latest updates", newest first. Click a post to edit it. Long posts get a "Read more" link automatically.'),
        h('div.toolbar', h('button.btn.solid', { onclick: () => {
          const p = { id: 'p' + Date.now().toString(36), date: today(), tag: D.tags[D.tags.length - 1] || 'BUILD', title: '', body: '', img: '' };
          D.posts.unshift(p); openItems.add(p.id); changed(); rerender();
          setTimeout(() => $('.item.open input')?.focus(), 0);
        } }, '+ NEW UPDATE')),
        D.posts.length ? null : h('div.empty', 'No posts yet.'),
        D.posts.map((p, i) => card(p.id, D.posts, i,
          { title: p.title, sub: [p.date, p.tag].filter(Boolean).join(' · ') },
          () => h('div.fields',
            field('Title', input(p, 'title', { display: true, placeholder: 'What happened?' }), { wide: true }),
            field('Date', input(p, 'date', { placeholder: 'e.g. 12 OCT 2026 (optional)' })),
            field('Tag', select(p, 'tag', D.tags.map((t) => [t, t]))),
            field('Text', input(p, 'body', { multiline: true, rows: 7 }), { wide: true }),
            field('Image', imageField(p, 'img', { after: rerender }), { wide: true, hint: 'Optional. Large photos are resized automatically.' })),
          { thumb: p.img, confirm: 'Delete this post?' })),
        group('TAGS', field('Filter tags', (() => {
          const el = h('input', { type: 'text', value: D.tags.join(', '), onchange: (e) => {
            const t = [...new Set(e.target.value.split(',').map((s) => s.trim().toUpperCase()).filter(Boolean))];
            if (t.length) { D.tags = t; changed(); rerender(); }
          } });
          return el;
        })(), { wide: true, hint: 'Comma separated. Only tags used by at least one post appear as filters on the site.' })),
      ],
    },

    general: {
      label: 'HERO & TEXT',
      render: () => {
        const s = D.site, hd = D.headings;
        return [
          h('h1.ptitle', 'Hero & general text'),
          h('p.phint', 'The big numbers, tagline and section headings.'),
          group('HERO', h('div.fields',
            field('Kicker line', input(s, 'kicker'), { wide: true }),
            field('Tagline', input(s, 'tagline', { multiline: true, rows: 2 }), { wide: true }),
            field('Target speed (km/h)', input(s, 'heroTarget', { type: 'number' })),
            field('Target label', input(s, 'heroTargetLabel')),
            field('Record speed (km/h)', input(s, 'heroRecord', { type: 'number' })),
            field('Record label', input(s, 'heroRecordLabel')),
            field('Bottom-left caption', input(s, 'heroFooter')),
            field('Hero 3D model', input(s, 'heroModel', { placeholder: 'assets/models/spearhead3.stl' }), { wide: true, hint: 'Binary STL, x along the length, y across the span, z up (mm). Files in assets/models/: spearhead3, spearhead, bwb, manta.' }))),
          group('SECTION HEADINGS', h('div.fields',
            field('Progress', input(hd, 'progress')),
            field('Prototypes', input(hd, 'prototypes')),
            field('Families', input(hd, 'families')),
            field('Timeline', input(hd, 'timeline')),
            field('Sponsors', input(hd, 'sponsors')))),
          group('FOOTER', h('div.fields', field('Footer text', input(s, 'footerText'), { wide: true }))),
        ];
      },
    },

    prototypes: {
      label: 'PROTOTYPES', count: () => D.prototypes.length,
      render: () => [
        h('h1.ptitle', 'Prototypes'),
        h('p.phint', 'Tabs in the Prototypes section. "Outline" picks the animated planform drawing; it morphs from the previous prototype\'s outline. With no outline, the first image is shown instead.'),
        h('div.toolbar', h('button.btn.solid', { onclick: () => {
          const p = { short: 'NEW', kicker: 'PROTOTYPE ' + String(D.prototypes.length + 1).padStart(2, '0'), name: 'NEW PROTOTYPE', shape: '', specs: [['SPAN', '']], note: '', imgs: [] };
          D.prototypes.push(p); openItems.add('proto' + (D.prototypes.length - 1)); changed(); rerender();
        } }, '+ ADD PROTOTYPE')),
        D.prototypes.map((p, i) => card('proto' + i, D.prototypes, i, { title: p.name, sub: p.kicker }, () => [
          h('div.fields',
            field('Tab label', input(p, 'short')),
            field('Name', input(p, 'name', { display: true })),
            field('Kicker', input(p, 'kicker'), { wide: true }),
            field('3D model', input(p, 'model', { placeholder: 'assets/models/….stl' }), { hint: 'Shown as a scroll-driven turntable. Empty = use the outline drawing.' }),
            field('Outline drawing', select(p, 'shape', [['', 'None (show first image)'], ['p1', 'Manta (P1)'], ['p2', 'Blended wing body (P2)'], ['sh', 'Spearhead 2.0']])),
            field('Note', input(p, 'note', { multiline: true, rows: 3 }), { wide: true })),
          h('div.gtitle', { style: { marginTop: '22px' } }, 'SPECS'),
          h('div.rows', p.specs.map((sp, j) => h('div.row',
            input(sp, 0, { placeholder: 'Label' }), input(sp, 1, { placeholder: 'Value' }), arrowBtns(p.specs, j)))),
          h('button.btn.sm', { style: { marginTop: '8px' }, onclick: () => { p.specs.push(['', '']); changed(); rerender(); } }, '+ SPEC'),
          h('div.gtitle', { style: { marginTop: '22px' } }, 'IMAGES'),
          h('div.rows', p.imgs.map((im, j) => h('div.row', imageField(im, 0), input(im, 1, { placeholder: 'Caption' }), arrowBtns(p.imgs, j)))),
          h('button.btn.sm', { style: { marginTop: '8px' }, onclick: () => { p.imgs.push(['', '']); changed(); rerender(); } }, '+ IMAGE'),
        ], { confirm: 'Delete this prototype?', moved: () => openItems.clear() })),
      ],
    },

    families: {
      label: 'FAMILIES', count: () => D.families.length,
      render: () => [
        h('h1.ptitle', 'Airframe families'),
        h('p.phint', 'Cards under the prototypes. Upload a render when the Fusion files are ready, and change or clear the status badge.'),
        h('div.toolbar', h('button.btn.solid', { onclick: () => { D.families.push({ name: 'NEW FAMILY', img: '', status: '' }); openItems.add('fam' + (D.families.length - 1)); changed(); rerender(); } }, '+ ADD FAMILY')),
        D.families.map((f, i) => card('fam' + i, D.families, i, { title: f.name, sub: f.status }, () => h('div.fields',
          field('Name', input(f, 'name', { display: true })),
          field('Status badge', input(f, 'status', { placeholder: 'Leave empty to hide' })),
          field('Render', imageField(f, 'img', { after: rerender }), { wide: true })), { thumb: f.img, confirm: 'Delete this family?', moved: () => openItems.clear() })),
      ],
    },

    timeline: {
      label: 'TIMELINE', count: () => D.phases.length,
      render: () => [
        h('h1.ptitle', 'Timeline'),
        h('p.phint', 'Phases before the current one show as DONE; later ones as NEXT.'),
        group('PROGRESS', h('div.fields', field('Current phase', select(D, 'currentPhase', D.phases.map((p, i) => [i, String(i + 1).padStart(2, '0') + ' · ' + (p.title || p.label)]), { number: true, after: rerender })))),
        h('div.toolbar', h('button.btn.solid', { onclick: () => { D.phases.push({ label: '', title: 'New phase', when: '', body: '' }); openItems.add('ph' + (D.phases.length - 1)); changed(); rerender(); } }, '+ ADD PHASE')),
        D.phases.map((p, i) => card('ph' + i, D.phases, i,
          { title: String(i + 1).padStart(2, '0') + ' · ' + p.title, sub: [i < D.currentPhase ? 'DONE' : i === D.currentPhase ? 'NOW' : 'NEXT', p.label, p.when].filter(Boolean).join(' · ') },
          () => h('div.fields',
            field('Title', input(p, 'title', { display: true }), { wide: true }),
            field('Short label', input(p, 'label', { placeholder: 'e.g. FLIGHT TEST' })),
            field('When', input(p, 'when', { placeholder: 'e.g. OCT 2026, NEXT, GOAL' })),
            field('Description', input(p, 'body', { multiline: true, rows: 4 }), { wide: true })),
          { confirm: 'Delete this phase?', moved: (a, b) => {
            openItems.clear();
            if (D.currentPhase === a) D.currentPhase = b; else if (D.currentPhase === b) D.currentPhase = a;
          } })),
      ],
    },

    instagram: {
      label: 'INSTAGRAM',
      render: () => [
        h('h1.ptitle', 'Instagram'),
        h('p.phint', 'Either embed a feed widget (e.g. from Behold, SnapWidget or LightWidget: paste its https:// embed URL), or pick posts by hand below. Tiles left empty show a render from the project instead.'),
        group('ACCOUNT', h('div.fields',
          field('Handle', input(D.site, 'instagramHandle', { placeholder: 'talaria.uav' })),
          field('Feed widget URL', input(D.site, 'instagramWidgetUrl', { placeholder: 'https://…' }), { hint: 'When set, this replaces the tiles below.' }))),
        group('TILES', h('div.rows', D.instagram.posts.map((g, i) => h('div.row',
          imageField(g, 'img'), input(g, 'link', { placeholder: 'Post link (optional)' }), arrowBtns(D.instagram.posts, i)))),
          h('button.btn.sm', { style: { marginTop: '10px' }, onclick: () => { D.instagram.posts.push({ img: '', link: '' }); changed(); rerender(); } }, '+ TILE')),
      ],
    },

    sponsors: {
      label: 'SPONSORS', count: () => D.sponsors.list.length,
      render: () => [
        h('h1.ptitle', 'Sponsor wall'),
        h('p.phint', 'Each sponsor gets its own banner: logo or name, a short description and a link.'),
        group('SETTINGS', h('div.fields',
          field('Open slots shown', input(D.sponsors, 'slots', { type: 'number' }), { hint: 'Empty "AWAITING" tiles under the sponsor banners. 0 hides them.' }),
          field('Sponsor contact email', input(D.site, 'sponsorEmail', { placeholder: 'you@example.com' }), { hint: 'Used by the "Become a sponsor" button.' }),
          field('Pitch text', input(D.sponsors, 'pitch', { multiline: true, rows: 2 }), { wide: true }))),
        h('div.toolbar', h('button.btn.solid', { onclick: () => { D.sponsors.list.push({ name: 'NEW SPONSOR', logo: '', url: '' }); openItems.add('sp' + (D.sponsors.list.length - 1)); changed(); rerender(); } }, '+ ADD SPONSOR')),
        D.sponsors.list.length ? null : h('div.empty', 'No sponsors yet.'),
        D.sponsors.list.map((s, i) => card('sp' + i, D.sponsors.list, i, { title: s.name, sub: s.url }, () => h('div.fields',
          field('Name', input(s, 'name', { display: true })),
          field('Website', input(s, 'url', { placeholder: 'https://…' })),
          field('What they do', input(s, 'desc', { multiline: true, rows: 3 }), { wide: true }),
          field('Logo', imageField(s, 'logo', { after: rerender }), { wide: true, hint: 'A white or light logo on a transparent background looks best.' })),
          { thumb: s.logo, confirm: 'Remove this sponsor?', moved: () => openItems.clear() })),
      ],
    },

    merch: {
      label: 'MERCH',
      render: () => {
        const box = h('div', h('div.empty', 'Loading sign-ups…'));
        loadSubscribers(box);
        return [
          h('h1.ptitle', 'Merch'),
          group('TEXT', h('div.fields',
            field('Title', input(D.merch, 'title')),
            field('Status', input(D.merch, 'status')),
            field('Blurb', input(D.merch, 'blurb', { multiline: true, rows: 2 }), { wide: true }))),
          group('“NOTIFY ME” SIGN-UPS', box),
        ];
      },
    },

    history: {
      label: 'HISTORY',
      render: () => {
        const box = h('div', h('div.empty', 'Loading…'));
        loadHistory(box);
        return [h('h1.ptitle', 'Publish history'), h('p.phint', 'The last 40 published versions. Restoring publishes that version again as the newest one, so it can be undone the same way.'), box];
      },
    },
  };


  /* ---------- panels added for the funding application content ---------- */
  const money = (n) => { try { return new Intl.NumberFormat('en-US', { style: 'currency', currency: D.funding.currency || 'USD', maximumFractionDigits: 0 }).format(n || 0); } catch (e) { return String(Math.round(n || 0)); } };
  function fundSummary() {
    const f = D.funding;
    const sum = (key, sts) => f.sources.filter((x) => x.stage === key && sts.includes(x.status)).reduce((a, x) => a + (Number(x.amount) || 0), 0);
    const rows = f.stages.map((st) => {
      const r = sum(st.key, ['committed', 'received']), p = sum(st.key, ['applied']), t = Number(st.target) || 0;
      return h('tr', h('td', st.name || st.key), h('td', money(r)), h('td', { style: { color: 'var(--muted)' } }, money(p)), h('td', money(t)), h('td', t ? Math.floor((r / t) * 100) + '%' : '–'));
    });
    const tot = (fn) => f.stages.reduce((a, st) => a + fn(st), 0);
    const T = tot((st) => Number(st.target) || 0), R = tot((st) => sum(st.key, ['committed', 'received']));
    return [h('table.sub-table', h('tr', h('th', 'STAGE'), h('th', 'RAISED'), h('th', 'APPLIED'), h('th', 'TARGET'), h('th', '%')), rows,
      h('tr', h('td', h('b', 'TOTAL')), h('td', h('b', money(R))), h('td', { style: { color: 'var(--muted)' } }, money(tot((st) => sum(st.key, ['applied'])))), h('td', h('b', money(T))), h('td', T ? Math.floor((R / T) * 100) + '%' : '–')))];
  }
  const STATUS = [['applied', 'Applied / pending'], ['committed', 'Committed'], ['received', 'Received'], ['declined', 'Declined']];

  Object.assign(PANELS, {
    funding: {
      label: 'FUNDING', count: () => D.funding.sources.length,
      render: () => {
        const f = D.funding;
        fundBox = h('div', fundSummary());
        return [
          h('h1.ptitle', 'Budget'),
          h('p.phint', 'The public Budget tab shows the targets only (total, each stage, and the current ask). Funding sources below are your private record and are never shown on the site.'),
          group('YOUR RECORD (PRIVATE)', fundBox),
          group('TEXT', h('div.fields',
            field('Heading', input(f, 'heading'), { wide: true }),
            field('Intro', input(f, 'intro', { multiline: true, rows: 3 }), { wide: true }),
            field('Call to action', input(f, 'cta', { multiline: true, rows: 2 }), { wide: true, hint: 'The button emails the sponsor contact address (Sponsors tab).' }),
            field('Currency', input(f, 'currency', { placeholder: 'USD' })))),
          h('div.toolbar', h('button.btn.solid', { onclick: () => {
            f.sources.unshift({ name: '', amount: 0, stage: (f.stages[0] || {}).key || '', status: 'applied', date: today(), public: false });
            openItems.add('src0'); changed(); rerender();
          } }, '+ ADD SOURCE'), h('span', { style: { color: 'var(--muted)' } }, 'Grants, sponsors, donations, applications')),
          f.sources.map((x, i) => card('src' + i, f.sources, i,
            { title: x.name || 'Unnamed source', sub: [money(x.amount), (f.stages.find((st) => st.key === x.stage) || {}).name, x.status.toUpperCase(), x.public ? 'PUBLIC' : 'PRIVATE'].filter(Boolean).join(' · ') },
            () => h('div.fields',
              field('Name', input(x, 'name', { display: true, placeholder: "e.g. Let's Make It Fund" })),
              field('Amount', input(x, 'amount', { type: 'number' })),
              field('Stage', select(x, 'stage', f.stages.map((st) => [st.key, st.name || st.key]))),
              field('Status', select(x, 'status', STATUS)),
              field('Date', input(x, 'date', { placeholder: 'e.g. 13 OCT 2026' }))),
            { confirm: 'Delete this funding source?', moved: () => openItems.clear() })),
          sub('STAGES'),
          f.stages.map((st, i) => card('stage' + i, f.stages, i, { title: st.name, sub: st.kicker + ' · target ' + money(st.target) }, () => h('div.fields',
            field('Name', input(st, 'name', { display: true })),
            field('Kicker', input(st, 'kicker')),
            field('Target', input(st, 'target', { type: 'number' })),
            field('Current ask', input(st, 'minimum', { type: 'number' }), { hint: 'Shown under the target. 0 hides it.' }),
            field('Ask label', input(st, 'minimumLabel', { placeholder: 'CURRENT ASK' })),
            field('Note', input(st, 'note', { multiline: true, rows: 2 }), { wide: true })),
            { confirm: 'Delete this stage? Sources assigned to it move to the first stage.', moved: () => openItems.clear() })),
          h('button.btn.sm', { style: { marginTop: '4px' }, onclick: () => {
            f.stages.push({ key: 'stage' + Date.now().toString(36), name: 'NEW STAGE', kicker: 'STAGE ' + (f.stages.length + 1), target: 0, minimum: 0, minimumLabel: '', note: '' });
            changed(); rerender();
          } }, '+ STAGE'),
        ];
      },
    },

    mission: {
      label: 'MISSION',
      render: () => {
        const m = D.mission;
        return [
          h('h1.ptitle', 'Mission'),
          h('p.phint', 'The two-phase story at the top of the page: Hermes (Phase 1), then Perseus (Phase 2).'),
          group('TEXT', h('div.fields', field('Heading', input(m, 'heading'), { wide: true }), field('Intro', input(m, 'intro', { multiline: true, rows: 3 }), { wide: true }))),
          m.phases.map((p, i) => card('mph' + i, m.phases, i, { title: p.name, sub: p.kicker }, () => [
            h('div.fields',
              field('Name', input(p, 'name', { display: true })),
              field('Kicker', input(p, 'kicker')),
              field('Description', input(p, 'body', { multiline: true, rows: 5 }), { wide: true })),
            sub('KEY FACTS'),
            rowList(p.stats, (x) => [input(x, 0, { placeholder: 'Label' }), input(x, 1, { placeholder: 'Value' })], () => ['', ''], '+ FACT'),
          ], { confirm: 'Delete this phase?', moved: () => openItems.clear() })),
          h('button.btn.sm', { onclick: () => { m.phases.push({ name: 'NEW', kicker: '', body: '', stats: [] }); changed(); rerender(); } }, '+ PHASE'),
          group('HOW WE BUILD', rowList(m.points, (x) => [input(x, 0, { placeholder: 'Title' }), input(x, 1, { placeholder: 'One line' })], () => ['', ''], '+ POINT')),
        ];
      },
    },

    challenges: {
      label: 'CHALLENGES', count: () => D.challenges.list.length,
      render: () => {
        const ch = D.challenges;
        return [
          h('h1.ptitle', 'Engineering challenges'),
          group('TEXT', h('div.fields', field('Heading', input(ch, 'heading'), { wide: true }))),
          h('div.toolbar', h('button.btn.solid', { onclick: () => { ch.list.push({ title: 'NEW CHALLENGE', stat: '', why: '', how: [] }); openItems.add('ch' + (ch.list.length - 1)); changed(); rerender(); } }, '+ ADD CHALLENGE')),
          ch.list.map((c, i) => card('ch' + i, ch.list, i, { title: c.title, sub: c.stat }, () => [
            h('div.fields',
              field('Title', input(c, 'title', { display: true })),
              field('Key figure', input(c, 'stat', { placeholder: 'e.g. MACH 0.42' })),
              field('Why it is hard', input(c, 'why', { multiline: true, rows: 4 }), { wide: true })),
            sub('OUR APPROACH'),
            rowList(c.how, (x, j) => input(c.how, j, { placeholder: 'One step' }), () => '', '+ STEP'),
          ], { confirm: 'Delete this challenge?', moved: () => openItems.clear() })),
        ];
      },
    },

    team: {
      label: 'TEAM', count: () => D.team.members.length,
      render: () => {
        const t = D.team;
        return [
          h('h1.ptitle', 'Team'),
          group('TEXT', h('div.fields', field('Heading', input(t, 'heading'), { wide: true }), field('Note under the team', input(t, 'note', { multiline: true, rows: 3 }), { wide: true }))),
          h('div.toolbar', h('button.btn.solid', { onclick: () => { t.members.push({ name: 'NEW MEMBER', role: '', bio: '', img: '' }); openItems.add('tm' + (t.members.length - 1)); changed(); rerender(); } }, '+ ADD MEMBER')),
          t.members.map((m, i) => card('tm' + i, t.members, i, { title: m.name, sub: m.role }, () => h('div.fields',
            field('Name', input(m, 'name', { display: true })),
            field('Role', input(m, 'role')),
            field('Bio', input(m, 'bio', { multiline: true, rows: 5 }), { wide: true }),
            field('Photo', imageField(m, 'img', { after: rerender }), { wide: true, hint: 'Optional. Without a photo, the first letter of the name is shown.' })),
            { thumb: m.img, confirm: 'Remove this member?', moved: () => openItems.clear() })),
        ];
      },
    },

    software: {
      label: 'SOFTWARE', count: () => D.software.cards.length,
      render: () => {
        const sw = D.software;
        return [
          h('h1.ptitle', 'Software design'),
          h('p.phint', 'The Software design tab. The search map and the pre-flight panel are illustrations with fixed example values; everything else here is editable.'),
          group('TEXT', h('div.fields', field('Heading', input(sw, 'heading'), { wide: true }), field('Intro', input(sw, 'intro', { multiline: true, rows: 3 }), { wide: true }),
            field('Note under the cards', input(sw, 'note', { multiline: true, rows: 2 }), { wide: true }))),
          group('PIPELINE STEPS', rowList(sw.pipeline, (x, j) => input(sw.pipeline, j, { placeholder: 'e.g. GPS TAG' }), () => '', '+ STEP')),
          h('div.toolbar', h('button.btn.solid', { onclick: () => { sw.cards.push({ kicker: '', title: 'NEW CARD', items: [] }); openItems.add('sw' + (sw.cards.length - 1)); changed(); rerender(); } }, '+ ADD CARD')),
          sw.cards.map((c, i) => card('sw' + i, sw.cards, i, { title: c.title, sub: c.kicker }, () => [
            h('div.fields', field('Title', input(c, 'title', { display: true })), field('Timing / kicker', input(c, 'kicker', { placeholder: 'e.g. EVERY FLIGHT' }))),
            sub('POINTS'),
            rowList(c.items, (x, j) => input(c.items, j, { placeholder: 'One point' }), () => '', '+ POINT'),
          ], { confirm: 'Delete this card?', moved: () => openItems.clear() })),
          group('ONE OPERATOR · SEARCH MAP', h('div.fields', field('Heading', input(sw.ops, 'heading'), { wide: true, hint: 'Leave empty to hide this block and the map.' }),
            field('Lead line', input(sw.ops, 'lead'), { wide: true }), field('Text under the map', input(sw.ops, 'body', { multiline: true, rows: 3 }), { wide: true }))),
          group('PRE-FLIGHT', h('div.fields', field('Heading', input(sw.preflight, 'heading'), { wide: true, hint: 'Leave empty to hide this block.' }),
            field('Text', input(sw.preflight, 'body', { multiline: true, rows: 2 }), { wide: true })),
            sub('QUESTIONS'),
            rowList(sw.preflight.checks, (x) => [input(x, 'kicker', { placeholder: 'FUEL' }), input(x, 'title', { placeholder: 'ENOUGH RANGE?' }), input(x, 'text', { placeholder: 'One line' })], () => ({ kicker: '', title: '', text: '' }), '+ QUESTION')),
          group('ONBOARD HARDWARE', rowList(sw.hardware, (x) => [input(x, 0, { placeholder: 'Item' }), input(x, 1, { placeholder: 'Value' })], () => ['', ''], '+ ROW')),
        ];
      },
    },

    gallery: {
      label: 'GALLERY', count: () => D.gallery.images.length,
      render: () => {
        const g = D.gallery;
        return [
          h('h1.ptitle', 'Render gallery'),
          h('p.phint', 'The first image is shown large. Visitors can click any image to enlarge it. With no images, the section is hidden.'),
          group('TEXT', h('div.fields', field('Heading', input(g, 'heading'), { wide: true }))),
          group('IMAGES', rowList(g.images, (x) => [imageField(x, 0), input(x, 1, { placeholder: 'Caption' })], () => ['', ''], '+ IMAGE')),
        ];
      },
    },
  });
  const ORDER = ['posts', 'funding', 'general', 'mission', 'prototypes', 'families', 'gallery', 'challenges', 'software', 'timeline', 'team', 'instagram', 'sponsors', 'merch', 'history'];

  async function loadSubscribers(box) {
    try {
      subscribers = (await api('/api/subscribe')).subscribers;
      const fmt = (t) => new Date(t).toLocaleString();
      box.replaceChildren(
        subscribers.length ? h('div.toolbar',
          h('span', { style: { color: 'var(--muted)', flex: 1 } }, subscribers.length + (subscribers.length === 1 ? ' person' : ' people') + ' waiting for merch'),
          h('button.btn.sm', { onclick: async () => { await navigator.clipboard.writeText(subscribers.map((s) => s.email).join(', ')); toast('Emails copied'); } }, 'COPY EMAILS'),
          h('button.btn.sm', { onclick: () => {
            const csv = 'email,signed_up\n' + subscribers.map((s) => `${s.email},${new Date(s.at).toISOString()}`).join('\n');
            h('a', { href: URL.createObjectURL(new Blob([csv], { type: 'text/csv' })), download: 'talaria-merch-signups.csv' }).click();
          } }, 'DOWNLOAD CSV')) : h('div.empty', 'No sign-ups yet.'),
        subscribers.length ? h('table.sub-table', h('tr', h('th', 'EMAIL'), h('th', 'SIGNED UP'), h('th')),
          subscribers.map((s) => h('tr', h('td', s.email), h('td', { style: { color: 'var(--muted)' } }, fmt(s.at)),
            h('td', h('button.icon.del', { title: 'Remove', onclick: async () => {
              if (!confirm('Remove ' + s.email + '?')) return;
              try { await api('/api/subscribe', { method: 'DELETE', body: JSON.stringify({ email: s.email }) }); loadSubscribers(box); } catch (x) { toast(x.message, true); }
            } }, '✕'))))) : null);
    } catch (x) { box.replaceChildren(h('div.empty', 'Could not load sign-ups: ' + x.message)); }
  }

  async function loadHistory(box) {
    try {
      const { versions } = await api('/api/history');
      if (!versions.length) return box.replaceChildren(h('div.empty', 'Nothing published yet.'));
      box.replaceChildren(h('table.sub-table', h('tr', h('th', 'PUBLISHED'), h('th'), h('th')),
        versions.map((v, i) => h('tr',
          h('td', new Date(v.at).toLocaleString()),
          h('td', { style: { color: 'var(--muted)' } }, i === 0 ? 'LIVE' : ''),
          h('td', i === 0 ? null : h('button.btn.sm', { onclick: async () => {
            if (dirty() && !confirm('You have unpublished changes. Restoring will throw them away. Continue?')) return;
            if (!confirm('Publish the version from ' + new Date(v.at).toLocaleString() + ' as the live site?')) return;
            try { const j = await api('/api/history', { method: 'POST', body: JSON.stringify({ id: v.id }) }); load(j); toast('Version restored and published'); }
            catch (x) { toast(x.message, true); }
          } }, 'RESTORE'))))));
    } catch (x) { box.replaceChildren(h('div.empty', 'Could not load history: ' + x.message)); }
  }

  /* ---------- shell ---------- */
  function render() {
    $('#side').replaceChildren(...ORDER.map((k) => [k, PANELS[k]]).map(([k, p]) =>
      h('button' + (k === tab ? '.on' : ''), { onclick: () => { tab = k; openItems.clear(); render(); $('#main').scrollTop = 0; try { localStorage.setItem('hermes_admin_tab', k); } catch (e) {} } },
        p.label, p.count ? h('span.count', p.count()) : null)));
    $('#main').replaceChildren(...[PANELS[tab].render()].flat(Infinity).filter(Boolean));
  }

  function load(j) {
    D = j.content; version = j.version; savedJSON = JSON.stringify(D);
    render(); changed();
  }

  async function publish(force) {
    if (!D) return;
    const btn = $('#publishBtn');
    btn.disabled = true; $('#status').textContent = 'Publishing…';
    try {
      const j = await api('/api/content', { method: 'PUT', body: JSON.stringify({ content: D, base: version, force: !!force }) });
      // Keep the editor's open/closed state; just adopt the normalized content.
      D = j.content; version = j.version; savedJSON = JSON.stringify(D);
      render(); changed();
      toast('Published. The live site updates within a few seconds.');
    } catch (x) {
      if (x.status === 409) {
        if (confirm('The site was published from somewhere else since you opened this page. Overwrite it with your version?')) return publish(true);
        $('#status').textContent = 'Not published: newer version exists. Reload to get it.';
        $('#status').className = 'status err';
      } else { toast(x.message, true); changed(); }
    }
  }

  function showLogin(msg) {
    $('#app').hidden = true; $('#login').hidden = false;
    $('.msg').textContent = msg || '';
    $('#login input').focus();
  }

  async function start() {
    $('#login').hidden = true; $('#app').hidden = false;
    try { const t = localStorage.getItem('hermes_admin_tab'); if (t && PANELS[t]) tab = t; } catch (e) {}
    $('#main').replaceChildren(h('div.empty', 'Loading…'));
    try { load(await api('/api/content?fresh=1')); }
    catch (x) { $('#main').replaceChildren(h('div.empty', 'Could not load content: ' + x.message)); }
  }

  $('#login form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const b = $('button', e.target); b.disabled = true; $('.msg').textContent = '';
    try { await api('/api/login', { method: 'POST', body: JSON.stringify({ password: e.target.password.value }) }); e.target.reset(); start(); }
    catch (x) { $('.msg').textContent = x.message; }
    finally { b.disabled = false; }
  });
  $('#publishBtn').onclick = () => publish();
  $('#discardBtn').onclick = () => { if (confirm('Throw away all unpublished changes?')) { D = JSON.parse(savedJSON); render(); changed(); } };
  $('#logoutBtn').onclick = async () => {
    if (dirty() && !confirm('You have unpublished changes. Sign out anyway?')) return;
    await fetch('/api/login', { method: 'DELETE' }); D = null; showLogin('Signed out.');
  };
  $('#previewBtn').onclick = () => {
    const p = $('#preview'), f = $('#previewFrame');
    p.hidden = !p.hidden;
    $('#previewBtn').classList.toggle('on', !p.hidden);
    if (!p.hidden && !f.src) f.src = '/?preview=1'; else sendPreview();
  };
  document.addEventListener('keydown', (e) => { if ((e.metaKey || e.ctrlKey) && e.key === 's') { e.preventDefault(); if (!$('#publishBtn').disabled) publish(); } });
  window.addEventListener('beforeunload', (e) => { if (dirty()) { e.preventDefault(); e.returnValue = ''; } });

  fetch('/api/login').then((r) => r.json()).then((j) => {
    if (j.admin) start();
    else showLogin(j.configured ? '' : 'ADMIN_PASSWORD is not set on the server yet.');
  }).catch(() => showLogin('Could not reach the server.'));
})();
