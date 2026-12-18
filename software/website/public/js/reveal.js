/* Hermes Spearhead 3.0 — scroll-driven product overview. This is the first thing on the page.
   Scroll scrubs all 480 frames of the reveal film (HermesReveal/final, graded) on a pinned canvas.
   Smoothness: frames load coarse-to-fine so a nearby frame is always ready, the playhead eases
   toward the scroll position on a time-based curve, and neighbouring frames are cross-faded so
   motion between whole frames stays continuous. Captions are real HTML timed to film frames;
   the hero copy (kicker, tagline, numbers, labels) comes from /admin via TalariaReveal.setContent. */
(() => {
  const root = document.getElementById('top');
  if (!root || !root.classList.contains('reveal')) return;

  const N = 480;                                   // film frames (24 fps, 20 s)
  const HOLD = 0.92;                               // last 8 % of the scroll holds the end card
  const IR = 1600 / 670;                           // frame aspect (2.39:1)
  const DIR = matchMedia('(min-width: 761px)').matches ? 'hd' : 'sd';
  const SRC = (k) => `/assets/reveal/${DIR}/${String(k).padStart(4, '0')}.webp`;
  // Shot cuts in film frames (on bar lines at 109 BPM): A macro · B profile · C sea · D plan · E rear · F head-on · G horizon
  const CUTS = [0, 53, 106, 159, 211, 264, 317, N];
  const RM = matchMedia('(prefers-reduced-motion: reduce)').matches;

  const site = {
    kicker: 'PUBLIC BUILD LOG · OPEN TO EVERYONE',
    tagline: 'HERMES: A SINGLE-FAN, 3D-PRINTED UAV BUILT TO BEAT THE BATTERY-EDF SPEED RECORD.',
    heroTarget: 519, heroTargetLabel: 'HERMES TARGET',
    heroRecord: 492.4, heroRecordLabel: 'CURRENT RECORD · 2023',
    heroFooter: 'SPEARHEAD 3.0 · T1',
  };

  const lockup = (cls = '') => `<div class="rv-lockup ${cls}"><img src="/assets/logo_mark.png" alt=""><span>HERMES</span></div>`;
  root.innerHTML = `
    <div class="rv-sticky">
      <canvas class="rv-canvas" aria-hidden="true"></canvas>
      <div class="rv-shade" aria-hidden="true"></div>
      <div class="rv-slate rv-tl" aria-hidden="true"><span data-s="heroFooter"></span><span>PROTOTYPE 04 · OGEE WING</span></div>
      <div class="rv-slate rv-tr" aria-hidden="true"><span>PHASE 01 · ELECTRIC DUCTED FAN</span><span class="rv-shot">01 / 05</span></div>

      <div class="rv-cap rv-intro" data-in="-99" data-out="46">
        <div class="rv-eyebrow" data-s="kicker"></div>
        <h1><img class="rv-logo" src="/assets/logo_talaria_white.png" alt="Talaria"></h1>
        <i class="rv-rule"></i>
        <p class="rv-tagline" data-s="tagline"></p>
      </div>

      <div class="rv-cap rv-center rv-high" data-in="60" data-out="103">
        ${lockup()}
        <span class="rv-label wide" data-s="heroFooter"></span>
        <span class="rv-mono dim">ONE FAN · 3D-PRINTED · BATTERY-ELECTRIC</span>
      </div>

      <div class="rv-cap rv-bl" data-in="112" data-out="156">
        <span class="rv-label" data-s="heroTargetLabel"></span><i class="rv-rule"></i>
        <div class="rv-big"><b data-n="count">0</b><small>KM/H</small></div>
        <span class="rv-mono" data-n="mach"></span>
      </div>

      <div class="rv-cap rv-bl" data-in="165" data-out="208">
        <h2 class="rv-title">OGEE WING</h2><i class="rv-rule long"></i>
        <dl class="rv-spec"><dt>SPAN</dt><dd>500 MM</dd><dt>WING AREA</dt><dd>0.156 M²</dd><dt>LE SWEEP</dt><dd>82° → 47° → 59°</dd><dt>SECTION</dt><dd>NACA 64A009</dd></dl>
      </div>

      <div class="rv-cap rv-br" data-in="217" data-out="261">
        <h2 class="rv-title">ONE FAN</h2><i class="rv-rule long"></i>
        <dl class="rv-spec"><dt>PROPULSION</dt><dd>SCHÜBELER DS-51 EDF</dd><dt>INLET</dt><dd>Ø104 MM ANNULAR</dd><dt>ESC</dt><dd>YGE 205 HVT</dd><dt>BUILD</dt><dd>3D-PRINTED · 46 PARTS</dd></dl>
      </div>

      <div class="rv-cap rv-split" data-in="270" data-out="314">
        <div><span class="rv-label">ALL-UP MASS</span><div class="rv-mid">4289 <small>G</small></div></div>
        <div class="c"><span class="rv-label">NOSE</span><div class="rv-mono">CLEAR PC · DJI O4 CAMERA</div></div>
        <div class="r"><span class="rv-label">STATIC MARGIN</span><div class="rv-mid">8.8 <small>%</small></div></div>
      </div>

      <div class="rv-cap rv-split" data-in="326" data-out="414">
        <div class="old"><span class="rv-label" data-s="heroRecordLabel"></span><div class="rv-mid"><span data-s="heroRecord"></span> <small>KM/H</small></div></div>
        <div class="c"><span class="rv-label">MARGIN</span><div class="rv-mono" data-n="delta"></div></div>
        <div class="r"><span class="rv-label" data-s="heroTargetLabel"></span><div class="rv-mid"><span data-s="heroTarget"></span> <small>KM/H</small></div></div>
      </div>

      <div class="rv-cap rv-center rv-end" data-in="426" data-out="9999">
        ${lockup('big')}
        <span class="rv-label wide" data-s="heroFooter"></span><i class="rv-rule tiny"></i>
        <p class="rv-tagline c" data-s="tagline"></p>
        <div class="rv-ctas">
          <a class="btn solid" href="#progress" data-go="progress">FOLLOW THE BUILD →</a>
        </div>
        <span class="rv-note">Computer-generated renders of the current design · first flight Feb 2027 · record attempt by June 2028</span>
      </div>

      <div class="rv-hint" aria-hidden="true">SCROLL <i></i></div>
      <div class="rv-bar" aria-hidden="true"></div>
    </div>`;

  const $ = (s) => root.querySelector(s), $$ = (s) => [...root.querySelectorAll(s)];
  const sticky = $('.rv-sticky'), canvas = $('canvas'), ctx = canvas.getContext('2d', { alpha: false });
  const caps = $$('.rv-cap').map((el) => ({ el, a: +el.dataset.in, b: +el.dataset.out, o: -1, end: el.classList.contains('rv-end') }));
  const counter = $('[data-n="count"]'), shotEl = $('.rv-shot'), slates = $$('.rv-slate'), hint = $('.rv-hint'), bar = $('.rv-bar'), shade = $('.rv-shade');

  /* ---------- content (editable in /admin) ---------- */
  const decimals = (v) => (String(v).split('.')[1] || '').length;
  function setContent(s) {
    Object.keys(site).forEach((k) => { if (s && s[k] !== undefined && s[k] !== '') site[k] = s[k]; });
    $$('[data-s]').forEach((el) => { el.textContent = site[el.dataset.s]; });
    const t = Number(site.heroTarget) || 0, r = Number(site.heroRecord) || 0, ms = t / 3.6;
    $('[data-n="mach"]').textContent = `${ms.toFixed(0)} M/S · MACH ${(ms / 343).toFixed(2)}`;
    const d = t - r;
    $('[data-n="delta"]').textContent = r > 0 ? `${d >= 0 ? '+' : '−'}${Math.abs(d).toFixed(1)} KM/H · ${d >= 0 ? '+' : '−'}${Math.abs((d / r) * 100).toFixed(1)} %` : '';
    lastCount = -1; kick();
  }
  window.TalariaReveal = { setContent };

  /* ---------- frames: coarse-to-fine loading ---------- */
  const imgs = new Array(N);
  const order = [], queued = new Uint8Array(N);
  for (const step of [48, 16, 8, 4, 2, 1]) for (let k = 0; k <= N; k += step) { const j = Math.min(k, N - 1); if (!queued[j]) { queued[j] = 1; order.push(j); } }
  let qi = 0, active = 0;
  function pump() {
    while (active < 6 && qi < order.length) {
      const k = order[qi++], im = new Image();
      active++;
      im.decoding = 'async';
      im.src = SRC(k);
      (im.decode ? im.decode() : new Promise((ok, no) => { im.onload = ok; im.onerror = no; }))
        .then(() => { imgs[k] = im; if (Math.abs(k - cur) < 48) { dirty = true; kick(); } })
        .catch(() => {})
        .finally(() => { active--; pump(); });
    }
  }
  pump();

  function nearest(k) {
    if (imgs[k]) return imgs[k];
    for (let d = 1; d < N; d++) {
      if (k - d >= 0 && imgs[k - d]) return imgs[k - d];
      if (k + d < N && imgs[k + d]) return imgs[k + d];
    }
    return null;
  }

  /* ---------- drawing ---------- */
  let L = { x: 0, y: 0, w: 0, h: 0, tall: false }, cw = 0, ch = 0;
  function size() {
    const dpr = Math.min(devicePixelRatio || 1, 2);
    const w = Math.round(sticky.clientWidth * dpr), h = Math.round(sticky.clientHeight * dpr);
    if (w === cw && h === ch) return;
    cw = canvas.width = w; ch = canvas.height = h;
    const cr = w / h;
    let iw, ih;
    if (cr >= IR) { iw = w; ih = w / IR; }                // ultra-wide: fill width
    else if (cr > 1.15) { ih = h; iw = h * IR; }          // laptop / desktop: fill height, crop sides
    else { iw = w * 1.55; ih = iw / IR; }                 // portrait: wide band, captions below
    const tall = cr <= 1.15;
    L = { x: (w - iw) / 2, y: tall ? h * 0.36 - ih / 2 : (h - ih) / 2, w: iw, h: ih, tall };
    dirty = true; kick();
  }

  function paint(im) { ctx.drawImage(im, L.x, L.y, L.w, L.h); }
  function draw() {
    const a = Math.floor(cur), t = cur - a;
    const A = nearest(a);
    if (!A) return;
    ctx.globalAlpha = 1;
    ctx.fillStyle = '#050607'; ctx.fillRect(0, 0, cw, ch);
    paint(A);
    const B = t > 0.004 && a + 1 < N ? imgs[a + 1] : null;
    if (B && B !== A) { ctx.globalAlpha = t; paint(B); ctx.globalAlpha = 1; }
    if (L.tall) {                                         // feather the band into the page on phones
      const f = L.h * 0.22;
      let g = ctx.createLinearGradient(0, L.y, 0, L.y + f);
      g.addColorStop(0, '#050607'); g.addColorStop(1, 'rgba(5,6,7,0)');
      ctx.fillStyle = g; ctx.fillRect(0, L.y - 1, cw, f + 1);
      g = ctx.createLinearGradient(0, L.y + L.h - f, 0, L.y + L.h);
      g.addColorStop(0, 'rgba(5,6,7,0)'); g.addColorStop(1, '#050607');
      ctx.fillStyle = g; ctx.fillRect(0, L.y + L.h - f, cw, f + 1);
    }
  }

  /* ---------- scroll → playhead ---------- */
  const clamp = (v, a, b) => (v < a ? a : v > b ? b : v);
  const smooth = (t) => t * t * (3 - 2 * t);
  const eout = (t) => 1 - Math.pow(1 - clamp(t, 0, 1), 3);
  function targetFrame() {
    const r = root.getBoundingClientRect(), span = r.height - sticky.clientHeight;
    const p = span > 0 ? clamp(-r.top / span, 0, 1) : 0;
    return Math.min(1, p / HOLD) * (N - 1);
  }

  let cur = 0, target = 0, drawnAt = -1, dirty = true, raf = 0, last = 0, lastCount = -1, lastShot = -1;
  function ui(f) {
    for (const c of caps) {
      const o = Math.round(Math.min(smooth(clamp((f - c.a) / 10, 0, 1)), smooth(clamp((c.b - f) / 10, 0, 1))) * 1000) / 1000;
      if (o === c.o) continue;
      c.o = o;
      const s = c.el.style;
      s.opacity = String(o);
      s.translate = RM ? '' : `0 ${((1 - o) * 18).toFixed(1)}px`;
      s.visibility = o > 0.001 ? 'visible' : 'hidden';
      if (c.end) c.el.classList.toggle('live', o > 0.6);
      if (c === caps[0]) shade.style.opacity = o.toFixed(3);
    }
    const tgt = Number(site.heroTarget) || 0;
    const v = tgt * eout((f - 114) / 30);
    const txt = v.toFixed(v >= tgt - 1e-6 ? decimals(site.heroTarget) : 0);
    if (txt !== lastCount) { counter.textContent = txt; lastCount = txt; }
    let shot = 0; while (shot < 6 && f >= CUTS[shot + 1]) shot++;
    if (shot !== lastShot) {
      lastShot = shot;
      shotEl.textContent = `0${clamp(shot, 1, 5)} / 05`;
      slates.forEach((s) => s.classList.toggle('on', shot >= 1 && shot <= 5));
    }
    hint.style.opacity = f < 8 ? 1 - f / 8 : 0;
    bar.style.scale = `${(f / (N - 1)).toFixed(4)} 1`;
  }

  function tick(now) {
    raf = 0;
    const dt = last ? Math.min(64, now - last) : 16;
    last = now;
    target = targetFrame();
    const d = target - cur;
    if (RM || Math.abs(d) < 0.003) cur = target;
    else cur += d * (1 - Math.exp(-dt / 120));          // ~120 ms ease: heavy, never laggy
    if (dirty || cur !== drawnAt) { draw(); drawnAt = cur; dirty = false; }
    ui(cur);
    if (cur !== target) raf = requestAnimationFrame(tick);
    else last = 0;
  }
  function kick() { if (!raf) raf = requestAnimationFrame(tick); }

  addEventListener('scroll', kick, { passive: true });
  new ResizeObserver(size).observe(sticky);
  setContent(window.__talariaSite || {});
  size();
  cur = targetFrame();                                  // reloads mid-page start where the page is
  kick();
})();
