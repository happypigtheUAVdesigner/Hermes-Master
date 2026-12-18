/* Talaria public site renderer. Content comes from /api/content (edited at /admin).
   In ?preview mode inside the editor, content arrives by postMessage instead. */
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const safeUrl = (v) => { const s = String(v || '').trim(); return /^(https?:\/\/|\/(?!\/)|assets\/|mailto:)/i.test(s) ? s : ''; };
  const pad = (n) => String(n).padStart(2, '0');
  const PREVIEW = new URLSearchParams(location.search).has('preview') && window.parent !== window;
  // Renders from the UAV EDF Project folder. Used for empty image slots and for any image that fails to load.
  const FALLBACK = ['renders/spearhead3-front34', 'project/spearhead-iso', 'renders/spearhead3-rear34', 'project/spearhead-assembly', 'renders/spearhead3-top-plan', 'project/c6-xl-chine-iso', 'renders/spearhead3-underside34', 'project/spearhead-ga', 'renders/spearhead3-side', 'project/spearhead3-neck', 'renders/spearhead3-head-on', 'project/spearhead-c3-sheet']
    .map((n) => `assets/${n}.webp`);
  const fallback = (i) => FALLBACK[((i % FALLBACK.length) + FALLBACK.length) % FALLBACK.length];
  // Top-level tabs: [hash, nav label, section ids shown on that tab (in page order)]
  const TABS = [
    ['about', 'ABOUT TALARIA', ['top', 'mission', 'team', 'instagram']],
    ['hermes', 'HERMES', ['hermes-intro', 'prototypes', 'gallery']],
    ['perseus', 'PERSEUS', ['perseus-intro', 'perseus-roadmap']],
    ['progress', 'PROGRESS', ['progress', 'timeline']],
    ['software', 'SOFTWARE DESIGN', ['software']],
    ['merch', 'MERCH', ['merch']],
  ];
  const tabOf = (id) => (TABS.find((t) => t[2].includes(id)) || TABS[0])[0];
  let TAB = 'about';

  let C = null;
  const S = { filter: 'ALL', open: {}, proto: -1, ph: { h: -1, p: -1 }, lightbox: '' };
  try { S.subscribed = localStorage.getItem('hermes_notify') === '1'; } catch (e) {}

  /* ---------- sections ---------- */

  // The hero is the scroll-driven Hermes overview (js/reveal.js); it shows the hero copy from /admin.
  function hero() {
    window.__talariaSite = C.site;
    window.TalariaReveal?.setContent(C.site);
  }

  function head(n, eyebrow, title) {
    return `<div class="ghost" aria-hidden="true">${esc(eyebrow.split(' ')[0])}</div><div class="head"><div class="eyebrow"><span class="hn"></span>${esc(eyebrow)}</div><h2>${esc(title)}</h2><div class="rule s"></div></div>`;
  }

  function mission() {
    const m = C.mission;
    $('#mission').innerHTML = head(1, 'MISSION', m.heading) + `
      ${m.intro ? `<p class="lede" data-rv>${esc(m.intro)}</p>` : ''}
      <div class="mphases">${m.phases.map((p, i) => `<div class="mphase" data-rv="${i % 2 ? 'right' : 'left'}">
        <div class="mk">${esc(p.kicker)}</div>
        <div class="mn">${esc(p.name)}</div>
        <p>${esc(p.body)}</p>
        <div class="mstats">${p.stats.map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('')}</div>
      </div>${i < m.phases.length - 1 ? '<div class="marrow" aria-hidden="true">→</div>' : ''}`).join('')}</div>
`;
  }

  // Hermes / Perseus overview at the top of their tabs, from the mission cards.
  function phaseIntro(sel, name) {
    const p = C.mission.phases.find((x) => x.name.toUpperCase() === name);
    $(sel).hidden = !p;
    if (!p) return;
    $(sel).innerHTML = head(0, p.kicker, p.name) + `
      <div class="mphase solo" data-rv><p>${esc(p.body)}</p>
        <div class="mstats">${p.stats.map(([k, v]) => `<div><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join('')}</div></div>`;
  }

  function gallery() {
    const g = C.gallery;
    $('#gallery').hidden = !g.images.length;
    if (!g.images.length) return;
    $('#gallery').innerHTML = `<div class="gal-pin"><div class="gal-sticky">` + head(4, 'RENDERS', g.heading) + `
      <div class="gal">${g.images.map(([src, alt], i) => `<figure class="${i === 0 ? 'wide' : ''}"><button data-zoom="${esc(safeUrl(src))}" aria-label="Enlarge ${esc(alt)}"><img src="${esc(safeUrl(src))}" alt="${esc(alt)}" loading="lazy"></button>${alt ? `<figcaption><span>${pad(i + 1)}</span>${esc(alt)}</figcaption>` : ''}</figure>`).join('')}</div></div></div>`;
  }

  // Illustrative multi-drone search (from the overview deck): four zones, lawnmower passes,
  // D3 breaks off to inspect a finding. Pure SVG/SMIL, so it animates without script.
  function searchMap() {
    const Z = [['#5b8def', 'D1'], ['#4cb88a', 'D2'], ['#d9a640', 'D3'], ['#e07a72', 'D4']];
    const zone = (i) => {
      const x0 = 24 + i * 188, x1 = x0 + 188, a = x0 + 22, b = x1 - 22;
      const rows = [52, 96, 140, 184, 228, 272];
      const d = rows.map((y, k) => (k ? `L${k % 2 ? b : a} ${rows[k - 1]} L${k % 2 ? b : a} ${y}` : `M${a} ${y}`)).join(' ') + ` L${rows.length % 2 ? b : a} ${rows[rows.length - 1]}`;
      return { x0, d };
    };
    const zones = Z.map((z, i) => ({ ...zone(i), c: z[0], n: z[1] }));
    const svg = `<svg viewBox="0 0 800 330" role="img" aria-label="Search area split into four zones, one drone per zone">
      <rect x="24" y="24" width="752" height="282" fill="none" stroke="rgba(233,236,239,0.55)" stroke-dasharray="6 6"/>
      ${zones.map((z, i) => `<rect x="${z.x0}" y="24" width="188" height="282" fill="${z.c}" fill-opacity="0.06"/>${i ? `<line x1="${z.x0}" y1="24" x2="${z.x0}" y2="306" stroke="${z.c}" stroke-opacity="0.35"/>` : ''}
        <path d="${z.d}" fill="none" stroke="${z.c}" stroke-opacity="0.75" stroke-width="1.6" ${i === 2 ? 'stroke-dasharray="0"' : ''}/>
        <text x="${z.x0 + 12}" y="296" fill="${z.c}" font-family="JetBrains Mono, monospace" font-size="12" letter-spacing="2">ZONE ${i + 1}</text>`).join('')}
      <circle cx="${24 + 2 * 188 + 120}" cy="210" r="13" fill="none" stroke="#fff" stroke-width="1.6"><animate attributeName="r" values="10;16;10" dur="1.8s" repeatCount="indefinite"/></circle>
      <circle cx="${24 + 2 * 188 + 120}" cy="210" r="4" fill="#fff"/>
      ${zones.map((z, i) => i === 2
        ? `<g><circle r="7" fill="${z.c}"><animateMotion dur="9s" repeatCount="indefinite" keyPoints="0;0.35;1;1" keyTimes="0;0.45;0.8;1" calcMode="linear" path="M${z.x0 + 22} 52 L${z.x0 + 166} 52 L${z.x0 + 166} 96 L${z.x0 + 96} 96 L${z.x0 + 120} 210"/></circle></g>`
        : `<g><circle r="7" fill="${z.c}"><animateMotion dur="${14 + i * 2}s" repeatCount="indefinite" path="${z.d}"/></circle></g>`).join('')}
    </svg>`;
    return `<div class="smap" data-rv>
      <div class="smap-top"><span>SEARCH AREA A</span><span><i class="live"></i>4 DRONES · LIVE · EXAMPLE</span></div>
      <div class="smap-body">
        <div class="smap-svg">${svg}<div class="smap-tip">TAP FINDING → D3 INSPECTS</div></div>
        <div class="smap-side">
          <div class="smap-k">LIVE FEEDS</div>
          <div class="feeds">${Z.map(([c, n]) => `<div class="feed${n === 'D3' ? ' on' : ''}"><i style="background:${c}"></i>${n}${n === 'D3' ? ' · INSPECT' : ''}</div>`).join('')}</div>
          <div class="smap-k">FINDINGS</div>
          <div class="find on"><b>POSSIBLE PERSON</b><span>ZONE 3 · D3 EN ROUTE</span></div>
          <div class="find"><b>DEBRIS</b><span>ZONE 1 · LOGGED</span></div>
        </div>
      </div>
    </div>`;
  }

  function software() {
    const sw = C.software;
    const sub = (t) => `<h3 class="swh" data-rv>${esc(t)}</h3>`;
    $('#software').innerHTML = head(0, 'SOFTWARE DESIGN', sw.heading) + `
      ${sw.intro ? `<p class="lede" data-rv>${esc(sw.intro)}</p>` : ''}
      ${sw.pipeline.length ? `<div class="pipe" data-rv>${sw.pipeline.map((x, i) => `${i ? '<span class="pa">→</span>' : ''}<span class="pc" style="--i:${i}">${esc(x)}</span>`).join('')}</div>` : ''}
      ${sw.cards.length ? `<div class="chal">${sw.cards.map((c, i) => `<div class="chcard" data-rv>
        <div class="chtop"><span class="n">${pad(i + 1)}${c.kicker ? ' · ' + esc(c.kicker) : ''}</span></div>
        <h3>${esc(c.title)}</h3>
        ${c.items.length ? `<ul>${c.items.map((h) => `<li>${esc(h)}</li>`).join('')}</ul>` : ''}
      </div>`).join('')}</div>` : ''}
      ${sw.note ? `<p class="swnote" data-rv>${esc(sw.note)}</p>` : ''}
      ${sw.ops.heading ? `<div class="swblock">${sub(sw.ops.heading)}${sw.ops.lead ? `<p class="swlead" data-rv>${esc(sw.ops.lead)}</p>` : ''}${searchMap()}${sw.ops.body ? `<p class="lede" data-rv style="margin-top:28px">${esc(sw.ops.body)}</p>` : ''}</div>` : ''}
      ${sw.preflight.heading ? `<div class="swblock">${sub(sw.preflight.heading)}
        <div class="pf">
          <div class="pf-l">${sw.preflight.checks.map((c, i) => `<div class="pfq" data-rv><span>${pad(i + 1)} · ${esc(c.kicker)}</span><b>${esc(c.title)}</b><p>${esc(c.text)}</p></div>`).join('')}
            ${sw.preflight.body ? `<p class="swnote">${esc(sw.preflight.body)}</p>` : ''}</div>
          <div class="pf-panel" data-rv="right">
            <div class="pf-top"><span>PRE-FLIGHT CHECK</span><span>AREA A · 4 DRONES · EXAMPLE</span></div>
            ${[['FUEL', '22% RESERVE', ''], ['EST. SEARCH TIME', '38 MIN', ''], ['WIND', '18 KM/H NW', 'PLAN ADJUSTED']].map(([k, v, f]) => `<div class="pf-row"><i>✓</i><div><span>${k}</span><b>${v}${f ? ` <em>${f}</em>` : ''}</b></div></div>`).join('')}
            <div class="pf-go">READY TO LAUNCH</div>
          </div>
        </div></div>` : ''}
      ${sw.hardware.length ? `<div class="swblock">${sub('ONBOARD HARDWARE')}<div class="hw">${sw.hardware.map(([k, v]) => `<div class="spec" data-rv><span>${esc(k)}</span><span>${esc(v)}</span></div>`).join('')}</div></div>` : ''}`;
  }

  function team() {
    const t = C.team, mail = C.site.sponsorEmail;
    $('#team').hidden = !t.members.length;
    if (!t.members.length) return;
    $('#team').innerHTML = head(9, 'TEAM', t.heading) + `
      <div class="team">${t.members.map((m) => `<div class="member" data-rv>
        <div class="mtop">${safeUrl(m.img) ? `<img class="av" src="${esc(safeUrl(m.img))}" alt="${esc(m.name)}" loading="lazy">` : `<span class="av">${esc((m.name || '?').trim().charAt(0))}</span>`}
          <div><div class="nm">${esc(m.name)}</div><div class="rl">${esc(m.role)}</div></div></div>
        <p>${esc(m.bio)}</p>
      </div>`).join('')}</div>
      ${t.note ? `<div class="pitch" data-rv><span>${esc(t.note)}</span>${mail ? `<a class="btn line" href="mailto:${esc(mail)}?subject=Working%20with%20Talaria">GET IN TOUCH →</a>` : ''}</div>` : ''}`;
  }

  function progress() {
    const all = C.posts;
    const used = new Set(all.map((p) => p.tag));
    const tags = ['ALL', ...C.tags.filter((t) => used.has(t))];
    if (!tags.includes(S.filter)) S.filter = 'ALL';
    const list = all.filter((p) => S.filter === 'ALL' || p.tag === S.filter);
    $('#progress').innerHTML = `<div class="ig-head" data-rv>${head(2, 'PROGRESS LOG', C.headings.progress)}<a class="btn solid" href="https://x.com/jaydensong_aero" target="_blank" rel="noopener">Follow @jaydensong_aero on X for the latest updates on Hermes!</a></div>` + `
      <div class="filters">${tags.map((t) => `<button class="chip${S.filter === t ? ' on' : ''}" data-filter="${esc(t)}">${esc(t)}</button>`).join('')}</div>
      ${list.length ? '' : '<div class="empty">No updates yet.</div>'}
      <div class="posts">${list.map((p) => {
        const n = all.length - all.indexOf(p), open = !!S.open[p.id], long = p.body.length > 150;
        const text = open || !long ? p.body : p.body.slice(0, 150).replace(/\s+\S*$/, '') + '…';
        const img = safeUrl(p.img);
        return `<article class="post" data-rv>
          ${img ? `<button class="pic" data-zoom="${esc(img)}" aria-label="Enlarge image"><img src="${esc(img)}" alt="${esc(p.title)}" loading="lazy"></button>` : ''}
          <div class="in">
            <div class="meta"><span>${p.date ? esc(p.date) + ' · ' : ''}LOG ${pad(n)}</span><b>${esc(p.tag)}</b></div>
            <h3>${esc(p.title)}</h3>
            <p>${esc(text)}</p>
            ${long ? `<button class="more" data-more="${esc(p.id)}">${open ? 'LESS ↑' : 'READ MORE ↓'}</button>` : ''}
          </div>
        </article>`;
      }).join('')}</div>`;
  }

  function prototypes() {
    const P = C.prototypes;
    if (S.proto < 0 || S.proto >= P.length) S.proto = Math.max(0, P.length - 1);
    const pr = P[S.proto];
    const prevShape = S.proto > 0 ? P[S.proto - 1].shape : '';
    const viz = !pr ? '' : safeUrl(pr.model)
      ? `<hermes-drone mode="turntable" src="${esc(safeUrl(pr.model))}"></hermes-drone>`
      : pr.shape
      ? `<hermes-evo to="${pr.shape}"${prevShape && prevShape !== pr.shape ? ` morph-from="${prevShape}"` : ''} scale="0.5"></hermes-evo>`
      : pr.imgs[0] ? `<img src="${esc(safeUrl(pr.imgs[0][0]))}" alt="${esc(pr.imgs[0][1])}">` : '';
    $('#prototypes').innerHTML = head(3, 'PROTOTYPES', C.headings.prototypes) + (!pr ? '<div class="empty">No prototypes yet.</div>' : `
      <div class="ptabs" style="--n:${P.length}">${P.map((p, i) => `<button class="ptab${i === S.proto ? ' on' : ''}" data-proto="${i}"><span>${pad(i + 1)}</span><span>${esc(p.short || p.name)}</span></button>`).join('')}</div>
      <div class="pbody">
        <div style="min-width:0">
          <div class="pviz">${viz}</div>
          <div class="thumbs">${pr.imgs.map(([src, alt]) => `<button class="thumb" data-zoom="${esc(safeUrl(src))}"><img src="${esc(safeUrl(src))}" alt="${esc(alt)}" loading="lazy"></button>`).join('')}</div>
        </div>
        <div style="min-width:0">
          <div class="pkicker">${esc(pr.kicker)}</div>
          <div class="pname">${esc(pr.name)}</div>
          ${pr.specs.map(([k, v]) => `<div class="spec"><span>${esc(k)}</span><span>${esc(v)}</span></div>`).join('')}
          ${pr.note ? `<p class="note">${esc(pr.note)}</p>` : ''}
        </div>
      </div>`) + (C.families.length ? `
      <div class="head" data-rv style="margin-top:80px;margin-bottom:32px"><div class="eyebrow">AIRFRAME FAMILIES</div><h3 style="font-size:clamp(22px,3vw,36px);letter-spacing:0.04em">${esc(C.headings.families)}</h3></div>
      <div class="fams">${C.families.map((f, i) => `<div class="fam" data-rv>
        <div class="pic"><img src="${esc(safeUrl(f.img) || fallback(i))}" alt="${esc(f.name)}" loading="lazy"></div>
        <div class="in"><div style="display:flex;flex-direction:column;gap:8px"><span class="n">FAMILY ${pad(i + 1)}</span><span class="name">${esc(f.name)}</span></div>${f.status ? `<span class="tag-dash">${esc(f.status)}</span>` : ''}</div>
      </div>`).join('')}</div>` : '');
    fitEvo();
  }

  // The 2D planform drawing uses absolute pixel scale; fit it to the box.
  const evoRO = new ResizeObserver(() => {
    const el = $('#prototypes hermes-evo'), w = el && el.parentElement.clientWidth;
    if (w) el.setAttribute('scale', Math.max(0.25, Math.min(0.98, (w / 2 - 70) / 400)).toFixed(3));
  });
  function fitEvo() {
    evoRO.disconnect();
    const el = $('#prototypes hermes-evo');
    if (el) evoRO.observe(el.parentElement);
  }

  function roadmap(sel, key, test, eyebrow, title) {
    const P = C.phases, NOW = C.currentPhase;
    const idx = P.map((_, i) => i).filter((i) => test(P[i]));
    const box = $(sel);
    if (!idx.length) { box.innerHTML = head(0, eyebrow, title) + '<div class="empty">No phases yet.</div>'; return; }
    if (!idx.includes(S.ph[key])) S.ph[key] = idx.includes(NOW) ? NOW : idx[0];
    const sel_ = S.ph[key], ph = P[sel_], done = idx.filter((i) => i < NOW).length;
    const state = (i) => (i < NOW ? 'done' : i === NOW ? 'now' : 'next');
    box.innerHTML = head(0, eyebrow, title) + `
      <div class="tl-scroll"><div class="tl" style="min-width:${Math.max(480, idx.length * 110)}px">
        <div class="track"></div><div class="fill" data-pct="${(done / idx.length) * 100}" style="width:calc(${(done / idx.length) * 100}% + 10px)"></div>
        <div class="steps" style="--n:${idx.length}">${idx.map((i, k) => `<button class="step ${state(i)}${i === sel_ ? ' sel' : ''}" data-rm="${key}" data-phase="${i}"><span class="dot"></span><span class="st">${pad(k + 1)} · ${state(i).toUpperCase()}</span><span class="tt">${esc(P[i].title)}</span></button>`).join('')}</div>
      </div></div>
      <div class="phase">
        <div class="l"><span>${pad(idx.indexOf(sel_) + 1)} · ${esc(ph.when || state(sel_).toUpperCase())}${ph.label ? ' · ' + esc(ph.label) : ''}</span><span>${esc(ph.title)}</span></div>
        <div class="r"><p>${esc(ph.body)}</p><div class="arrows"><button data-rm="${key}" data-step="-1" aria-label="Previous phase">←</button><button data-rm="${key}" data-step="1" aria-label="Next phase">→</button></div></div>
      </div>`;
  }
  const isPerseus = (p) => /^PERSEUS/i.test(p.label);
  const timeline = () => roadmap('#timeline', 'h', (p) => !isPerseus(p), 'ROADMAP', C.headings.timeline);
  const perseusRoadmap = () => roadmap('#perseus-roadmap', 'p', isPerseus, 'ROADMAP', 'PERSEUS · P1 – P4');

  function instagram() {
    const s = C.site, url = `https://www.instagram.com/${encodeURIComponent(s.instagramHandle)}/`;
    const widget = /^https:\/\//i.test(s.instagramWidgetUrl) ? s.instagramWidgetUrl : '';
    $('#instagram').innerHTML = `
      <div class="ig-head" data-rv>${head(10, 'INSTAGRAM', '@' + s.instagramHandle)}<a class="btn solid" href="${esc(url)}" target="_blank" rel="noopener">FOLLOW ON INSTAGRAM ↗</a></div>
      ${widget ? `<iframe class="ig-frame" src="${esc(widget)}" title="Instagram feed" loading="lazy"></iframe>` : `
      <div class="ig-grid">${C.instagram.posts.map((g, i) => {
        const img = safeUrl(g.img) || fallback(i + 2), link = safeUrl(g.link) || url;
        return `<a class="ig-tile" href="${esc(link)}" target="_blank" rel="noopener"><img src="${esc(img)}" alt="Instagram post ${i + 1}" loading="lazy"></a>`;
      }).join('')}</div>`}`;
  }

  function merch() {
    const m = C.merch;
    $('#merch').innerHTML = `<div class="merch-in">
      <div class="merch-l" data-rv><div class="eyebrow"><span class="hn"></span>MERCH</div><div class="big">${esc(m.title)}</div><div class="soon">${esc(m.status)}</div></div>
      <div class="merch-r" data-rv>
        <span>${esc(m.blurb)}</span>
        ${S.subscribed ? `<div class="ok">✓ YOU'RE ON THE LIST</div>` : `
        <form class="notify" novalidate>
          <input type="email" name="email" placeholder="you@email.com" autocomplete="email" required aria-label="Email address">
          <input class="hp" type="text" name="website" tabindex="-1" autocomplete="off" aria-hidden="true">
          <button type="submit">NOTIFY ME</button>
        </form>
        <span class="err" role="status"></span>`}
      </div></div>`;
  }

  function footer() {
    const h = C.site.instagramHandle;
    $('footer').innerHTML = `<img src="assets/logo_mark.png" alt="Talaria mark"><span>${esc(C.site.footerText)}</span><a href="https://www.instagram.com/${encodeURIComponent(h)}/" target="_blank" rel="noopener">@${esc(h)}</a>`;
  }

  function lightbox() {
    const el = $('.lightbox');
    el.hidden = !S.lightbox;
    if (S.lightbox) $('img', el).src = S.lightbox;
  }

  function renderAll(withHero) {
    if (withHero) hero();
    mission(); phaseIntro('#hermes-intro', 'HERMES'); phaseIntro('#perseus-intro', 'PERSEUS');
    progress(); prototypes(); gallery(); software(); timeline(); perseusRoadmap(); team(); instagram(); merch(); footer();
    showTab(TAB, false);
    $('.loading')?.remove();
    reveal();
  }

  /* ---------- behaviour ---------- */

  /* ---------- scroll-driven motion ----------
     Everything below is tied to scroll position (and reverses when you scroll back),
     eased toward its target each frame so it feels heavy rather than twitchy.
     Off in the editor preview and for visitors who ask for reduced motion. */
  const MOTION = !PREVIEW && !matchMedia('(prefers-reduced-motion: reduce)').matches;
  const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
  const ease = (t) => 1 - Math.pow(1 - t, 3);
  const motion = (() => {
    let items = [], hero = null, gal = null, raf = 0;
    const bar = document.createElement('div'); bar.className = 'scrollbar'; document.body.append(bar);
    const moneyFmt = {};
    const fmt = (v, cur) => { try { return (moneyFmt[cur] ||= new Intl.NumberFormat('en-US', { style: 'currency', currency: cur, maximumFractionDigits: 0 })).format(v); } catch (e) { return Math.round(v).toLocaleString('en-US'); } };

    function refresh() {
      if (!MOTION) return;
      items = [];
      const add = (sel, kind, k = 0.14) => document.querySelectorAll(sel).forEach((el) => items.push({ el, kind, k, cur: 0 }));
      document.querySelectorAll('[data-rv]').forEach((el) => {
        const sib = [...el.parentElement.children].filter((c) => c.hasAttribute('data-rv'));
        items.push({ el, kind: 'rv', k: 0.11, cur: 0, i: sib.indexOf(el), dir: el.dataset.rv });
      });
      add('.head', 'head', 0.12);
      add('.ghost', 'ghost', 0.2);
      add('.post .pic img, .fam .pic img, .ig-tile img, .thumb img', 'par', 0.2);
      add('.fbar [data-w]', 'bar', 0.09);
      add('[data-money]', 'money', 0.09);
      add('.tl .fill', 'tl', 0.08);
      add('.step', 'step', 0.12);
      add('#prototypes hermes-drone', 'spin', 0.2);
      add('.merch-l .big', 'big', 0.14);
      add('.ig-tile', 'tile', 0.12);
      hero = { el: $('.hero-in'), drone: $('.hero-drone'), dr: $('.hero-drone hermes-drone'), foot: $('.hero-foot'), shade: $('.hero-shade'), cur: 0 };
      // Gallery: pin the section and slide the track sideways on wide screens.
      const pin = $('.gal-pin'), track = $('.gal');
      gal = null;
      if (pin && track) {
        pin.style.height = '';
        if (matchMedia('(min-width: 900px)').matches) {
          const sticky = $('.gal-sticky');
          const dist = Math.max(0, track.scrollWidth - sticky.clientWidth + 48);
          pin.style.height = (innerHeight + dist) + 'px';
          gal = { pin, track, dist, cur: 0 };
        } else track.style.translate = '';
      }
      kick();
    }

    function kick() { if (!raf) raf = requestAnimationFrame(frame); }

    function frame() {
      raf = 0;
      if (!MOTION) return;
      const H = innerHeight, Y = scrollY;
      let moving = false;
      const step = (o, target) => { const d = target - o.cur; if (Math.abs(d) > 0.0005) { o.cur += d * o.k; moving = true; } else o.cur = target; return o.cur; };
      // read everything first, then write, so the browser lays out once per frame
      const rects = items.map((o) => (o.el.isConnected ? o.el.getBoundingClientRect() : null));
      const galRect = gal && gal.pin.getBoundingClientRect();
      const doc = document.documentElement.scrollHeight - H;

      bar.style.scale = `${doc > 0 ? Y / doc : 0} 1`;

      if (hero && hero.el) {
        hero.k = 0.2;
        const hp = step(hero, clamp01(Y / (H * 0.9)));
        hero.el.style.translate = `0 ${-hp * 160}px`;
        hero.el.style.opacity = String(Math.max(0, 1 - hp * 1.5));
        hero.el.style.filter = hp > 0.02 ? `blur(${hp * 6}px)` : '';
        if (hero.drone) hero.drone.style.scale = String(1 + hp * 0.35);
        if (hero.dr) hero.dr.scrollP = hp;
        if (hero.foot) hero.foot.style.opacity = String(Math.max(0, 1 - hp * 3));
        if (hero.shade) hero.shade.style.opacity = String(1 - hp * 0.6);
      }

      items.forEach((o, n) => {
        const r = rects[n];
        if (!r) return;
        const s = o.el.style;
        if (o.kind === 'rv') {
          const e = ease(step(o, clamp01((H - r.top - (o.i % 6) * 55) / (H * 0.3))));
          s.opacity = String(e);
          s.translate = o.dir === 'left' ? `${(1 - e) * -120}px 0` : o.dir === 'right' ? `${(1 - e) * 120}px 0` : `0 ${(1 - e) * 80}px`;
          s.scale = String(0.94 + 0.06 * e);
        } else if (o.kind === 'head') {
          const e = ease(step(o, clamp01((H * 0.95 - r.top) / (H * 0.45))));
          const h2 = o.el.querySelector('h2'), rule = o.el.querySelector('.rule'), eb = o.el.querySelector('.eyebrow');
          if (h2) { h2.style.clipPath = `inset(-20% ${(1 - e) * 100}% -20% 0)`; h2.style.translate = `${(1 - e) * -60}px 0`; }
          if (rule) rule.style.scale = `${e} 1`;
          if (eb) { eb.style.opacity = String(e); eb.style.letterSpacing = `${0.24 + (1 - e) * 0.5}em`; }
        } else if (o.kind === 'ghost') {
          const c = step(o, (r.top + r.height / 2 - H / 2) / H);
          s.translate = `${c * 30}vw 0`;
        } else if (o.kind === 'par') {
          const c = step(o, clamp01((H - r.top) / (H + r.height)) - 0.5);
          if (o.el.tagName === 'IMG') s.translate = `0 ${c * -16}%`;
          else s.translate = `0 ${c * -50}px`;
        } else if (o.kind === 'bar') {
          const e = ease(step(o, clamp01((H * 0.92 - r.top) / (H * 0.4))));
          s.width = (Number(o.el.dataset.w) * e) + '%';
        } else if (o.kind === 'money') {
          const e = ease(step(o, clamp01((H * 0.92 - r.top) / (H * 0.4))));
          o.el.textContent = fmt(Number(o.el.dataset.money) * e, o.el.dataset.cur || 'USD');
        } else if (o.kind === 'tl') {
          const e = ease(step(o, clamp01((H * 0.85 - r.top) / (H * 0.5))));
          s.width = `calc(${Number(o.el.dataset.pct) * e}% + ${10 * e}px)`;
        } else if (o.kind === 'step') {
          const e = ease(step(o, clamp01((H * 0.9 - r.top - (r.left / innerWidth) * H * 0.25) / (H * 0.3))));
          s.opacity = String(e); s.translate = `0 ${(1 - e) * 40}px`;
        } else if (o.kind === 'spin') {
          const sec = o.el.closest('.pbody').getBoundingClientRect();
          o.el.scrollP = step(o, clamp01((H - sec.top) / (H + sec.height)));
        } else if (o.kind === 'big') {
          const e = ease(step(o, clamp01((H - r.top) / (H * 0.8))));
          s.scale = String(0.7 + 0.3 * e); s.opacity = String(e); s.letterSpacing = `${0.02 + (1 - e) * 0.3}em`;
        } else if (o.kind === 'tile') {
          const e = ease(step(o, clamp01((H - r.top - ((r.left / innerWidth) * H * 0.2)) / (H * 0.3))));
          s.opacity = String(e); s.scale = String(0.8 + 0.2 * e); s.rotate = `${(1 - e) * (r.left < innerWidth / 2 ? -6 : 6)}deg`;
        }
      });

      if (gal) {
        gal.k = 0.16;
        const g = step(gal, clamp01(-galRect.top / Math.max(1, galRect.height - H)));
        gal.track.style.translate = `${-g * gal.dist}px 0`;
      }
      if (moving) kick();
    }

    if (MOTION) {
      addEventListener('scroll', kick, { passive: true });
      let rt; addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(refresh, 150); });
      document.documentElement.classList.add('motion');
    }
    return { refresh };
  })();
  const reveal = () => motion.refresh();

  // Show one tab's sections, number its headings, and re-measure the scroll effects.
  function showTab(tab, scrollTop = true) {
    const t = TABS.find((x) => x[0] === tab) || TABS[0];
    TAB = t[0];
    TABS.forEach(([, , ids]) => ids.forEach((id) => { const el = document.getElementById(id); if (el) el.toggleAttribute('data-off', !t[2].includes(id)); }));
    let n = 0;
    t[2].forEach((id) => { const el = document.getElementById(id); if (el && !el.hidden) el.querySelectorAll('.hn').forEach((h) => { h.textContent = pad(++n) + ' — '; }); });
    document.querySelectorAll('.nav-links a').forEach((a) => a.classList.toggle('on', a.dataset.tab === TAB));
    document.title = (t[0] === 'about' ? 'TALARIA — Hermes & Perseus' : t[1].charAt(0) + t[1].slice(1).toLowerCase() + ' · TALARIA');
    $('.nav').classList.remove('open');
    if (scrollTop) window.scrollTo({ top: 0, behavior: 'instant' });
    if (C) reveal();
  }
  function openTab(tab) {
    if (location.hash !== '#' + tab) history.pushState(null, '', '#' + tab);
    showTab(tab);
  }
  // Jump to a section, switching tab first if needed.
  function go(id) {
    const tab = tabOf(id);
    if (tab !== TAB) openTab(tab);
    const el = document.getElementById(id), first = (TABS.find((t) => t[0] === tab) || TABS[0])[2][0] === id;
    if (el && !first) setTimeout(() => window.scrollTo({ top: el.getBoundingClientRect().top + window.scrollY - 68, behavior: 'smooth' }), 60);
    $('.nav').classList.remove('open');
  }
  const fromHash = () => {
    const h = decodeURIComponent(location.hash.slice(1));
    if (TABS.some((t) => t[0] === h)) return showTab(h);
    if (h && document.getElementById(h)) return go(h);
    showTab('about');
  };
  window.addEventListener('popstate', fromHash);

  document.addEventListener('click', (e) => {
    const t = e.target.closest('[data-tab],[data-go],[data-filter],[data-more],[data-proto],[data-phase],[data-step],[data-zoom],.lightbox,.nav-toggle,[data-top]');
    if (!t) return;
    const d = t.dataset;
    if (t.matches('.nav-toggle')) return $('.nav').classList.toggle('open');
    if ('top' in d) { e.preventDefault(); return window.scrollTo({ top: 0, behavior: 'smooth' }); }
    if (d.tab) { e.preventDefault(); return openTab(d.tab); }
    if (d.go) { e.preventDefault(); return go(d.go); }
    if (d.filter) { S.filter = d.filter; progress(); return reveal(); }
    if (d.more) { S.open[d.more] = !S.open[d.more]; return progress(); }
    if (d.proto) { S.proto = Number(d.proto); prototypes(); return reveal(); }
    if (d.phase || d.step) {
      const k = d.rm, draw = k === 'p' ? perseusRoadmap : timeline;
      if (d.phase) S.ph[k] = Number(d.phase);
      else {
        const idx = C.phases.map((_, i) => i).filter((i) => (k === 'p') === isPerseus(C.phases[i])), pos = idx.indexOf(S.ph[k]);
        S.ph[k] = idx[(pos + Number(d.step) + idx.length) % idx.length];
      }
      draw(); return reveal();
    }
    if (d.zoom) { S.lightbox = d.zoom; return lightbox(); }
    if (t.matches('.lightbox')) { S.lightbox = ''; return lightbox(); }
  });
  // Broken image → swap in a project render (at most twice, then hide). Logos are left alone.
  document.addEventListener('error', (e) => {
    const img = e.target;
    if (!(img instanceof HTMLImageElement) || /logo_/.test(img.getAttribute('src') || '')) return;
    if (img.closest('.sbanner, .slot')) { img.style.display = 'none'; return; }   // a sponsor's logo is never replaced by a render
    const tries = Number(img.dataset.fb || 0);
    if (tries >= 2) { img.style.visibility = 'hidden'; return; }
    img.dataset.fb = tries + 1;
    const seed = [...(img.getAttribute('src') || '')].reduce((a, c) => a + c.charCodeAt(0), 0);
    img.src = fallback(seed + tries);
    const z = img.closest('[data-zoom]');
    if (z) z.dataset.zoom = img.getAttribute('src');
  }, true);

  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && S.lightbox) { S.lightbox = ''; lightbox(); } });

  document.addEventListener('submit', async (e) => {
    const f = e.target.closest('.notify');
    if (!f) return;
    e.preventDefault();
    const err = $('#merch .err'), btn = $('button', f);
    const email = f.email.value.trim();
    if (!/^\S+@\S+\.\S+$/.test(email)) { err.textContent = 'Enter a valid email'; return; }
    if (PREVIEW) { err.textContent = 'Preview only: sign-ups are disabled here.'; return; }
    btn.disabled = true; err.textContent = '';
    try {
      const r = await fetch('/api/subscribe', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, website: f.website.value }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || 'Could not sign up. Try again.');
      S.subscribed = true;
      try { localStorage.setItem('hermes_notify', '1'); } catch (e2) {}
      merch();
    } catch (x) { err.textContent = x.message; btn.disabled = false; }
  });

  $('.nav-links').innerHTML = TABS.map(([tab, label]) => `<a href="#${tab}" data-tab="${tab}">${label}</a>`).join('');

  /* ---------- boot ---------- */

  if (PREVIEW) {
    window.addEventListener('message', (e) => {
      if (e.origin !== location.origin || !e.data || e.data.type !== 'hermes-preview') return;
      const first = !C;
      const heroChanged = first || JSON.stringify(C.site) !== JSON.stringify(e.data.content.site);
      C = e.data.content;
      renderAll(heroChanged);
    });
    window.parent.postMessage({ type: 'hermes-preview-ready' }, location.origin);
  } else {
    fetch('/api/content').then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then((j) => { C = j.content; renderAll(true); fromHash(); })
      .catch(() => { $('.loading').textContent = 'COULD NOT LOAD CONTENT. REFRESH TO TRY AGAIN.'; });
  }
})();
