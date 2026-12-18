/* Hermes deck effects: <hermes-drone mode="fly|turntable|wire|cfrp|explode|bli">, <hermes-morph>, <hermes-vortex>, <hermes-airfoil>, <hermes-cg> */
(function () {
  if (window.__hermesFx) return; window.__hermesFx = 1;
  const STL = new URL('assets/spearhead.stl', document.baseURI).href;
  const MONO = '"JetBrains Mono", ui-monospace, monospace';
  const ss = (t) => { t = Math.max(0, Math.min(1, t)); return t * t * (3 - 2 * t); };
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  /* ---------- activation gating (only animate on the active slide) ---------- */
  class HxBase extends HTMLElement {
    connectedCallback() {
      Object.assign(this.style, { display: 'block', position: 'relative', width: '100%', height: '100%', overflow: 'hidden' });
      this._sec = this.closest('section');
      this._on = false;
      this._iv = setInterval(() => this._check(), 200);
      this._check();
    }
    disconnectedCallback() { clearInterval(this._iv); if (this._on) { this._on = false; this.stop(); } }
    _check() {
      const act = (!this._sec || this._sec.hasAttribute('data-deck-active')) && this.clientWidth > 0;
      if (act && !this._on) { this._on = true; this.start(); }
      else if (!act && this._on) { this._on = false; this.stop(); }
    }
    start() {} stop() {}
  }

  /* ---------- 2D canvas base ---------- */
  class Hx2D extends HxBase {
    start() {
      this.c = document.createElement('canvas');
      Object.assign(this.c.style, { position: 'absolute', inset: '0', width: '100%', height: '100%' });
      this.appendChild(this.c); this.x = this.c.getContext('2d');
      this.t0 = performance.now(); this.setup && this.setup();
      const loop = (now) => {
        if (!this._on) return;
        const w = this.clientWidth, h = this.clientHeight, d = 2;
        if (this.c.width !== w * d || this.c.height !== h * d) { this.c.width = w * d; this.c.height = h * d; }
        this.x.setTransform(d, 0, 0, d, 0, 0);
        this.draw((now - this.t0) / 1000, w, h);
        this.raf = requestAnimationFrame(loop);
      };
      this.raf = requestAnimationFrame(loop);
    }
    stop() { cancelAnimationFrame(this.raf); if (this.c) this.c.remove(); this.c = null; }
  }

  /* ---------- three.js loading + shared STL geometry ---------- */
  let TP; const GP = {};
  const three = () => TP || (TP = Promise.all([
    import('https://esm.sh/three@0.160.0'),
    import('https://esm.sh/three@0.160.0/examples/jsm/environments/RoomEnvironment.js').catch(() => null),
    import('https://esm.sh/three@0.160.0/examples/jsm/utils/BufferGeometryUtils.js').catch(() => null),
  ]).then(([T, R, U]) => ({ T, Room: R && R.RoomEnvironment, U })));

  const PARTS = {
    A: { label: 'A  NOSE', off: [-150, 0, 0] },
    B: { label: 'B  FOREBODY', off: [0, 0, 0] },
    L: { label: 'B  HATCH LID', off: [0, 95, 0] },
    C: { label: 'C  ESC POD', off: [40, -110, 0] },
    D: { label: 'D  NACELLE', off: [110, 0, 0] },
    E: { label: 'E  NOZZLE', off: [240, 0, 0] },
    FR: { label: 'F  WING', off: [50, 0, -130] }, FL: { label: '', off: [50, 0, 130] },
    HR: { label: 'H  ELEVON', off: [130, 0, -175] }, HL: { label: '', off: [130, 0, 175] },
    GR: { label: 'G  FIN', off: [250, 80, -45] }, GL: { label: '', off: [250, 80, 45] },
  };
  function partOf(x, y, z) {
    const ay = Math.abs(y);
    if (z > 58 && x > 560) return y > 0 ? 'GR' : 'GL';
    if (ay >= 60 && z < 35) {
      if (x > 598 && ay >= 99 && ay <= 212) return y > 0 ? 'HR' : 'HL';
      return y > 0 ? 'FR' : 'FL';
    }
    if (x < 136) return 'A';
    if (x < 426) return (z > 21 && x > 150 && x < 402) ? 'L' : 'B';
    if (x < 530 && ay < 40 && Math.abs(z) < 40) return 'C';
    if (x < 530 && Math.abs(z) < 4 && ay < 55) return 'C';
    if (x < 625) return 'D';
    return 'E';
  }
  // Any binary STL in the same axes (x = length, y = span, z = up, mm). The original
  // Spearhead file is split into named parts for the explode/cfrp modes; other models
  // are one part, centred on their bounding box.
  const geo = (url = STL) => GP[url] || (GP[url] = (async () => {
    const { T, U } = await three();
    const buf = await (await fetch(url)).arrayBuffer();
    const dv = new DataView(buf); const n = dv.getUint32(80, true);
    const split = url === STL;
    const B = {}; Object.keys(PARTS).forEach((k) => (B[k] = []));
    const v = new Float32Array(9);
    let ox = 356, oy = 0, oz = 0;
    if (!split) {
      const mn = [Infinity, Infinity, Infinity], mx = [-Infinity, -Infinity, -Infinity];
      for (let i = 0; i < n; i++) for (let k = 0; k < 9; k++) { const a = dv.getFloat32(84 + i * 50 + 12 + k * 4, true), d = k % 3; if (a < mn[d]) mn[d] = a; if (a > mx[d]) mx[d] = a; }
      ox = (mn[0] + mx[0]) / 2; oy = (mn[1] + mx[1]) / 2; oz = (mn[2] + mx[2]) / 2;
    }
    for (let i = 0; i < n; i++) {
      const o = 84 + i * 50 + 12;
      for (let k = 0; k < 9; k++) v[k] = dv.getFloat32(o + k * 4, true);
      const cx = (v[0] + v[3] + v[6]) / 3, cy = (v[1] + v[4] + v[7]) / 3, cz = (v[2] + v[5] + v[8]) / 3;
      const arr = B[split ? partOf(cx, cy, cz) : 'B'];
      for (let p = 0; p < 3; p++) arr.push(v[p * 3] - ox, v[p * 3 + 2] - oz, -(v[p * 3 + 1] - oy));
    }
    const out = {};
    for (const k in B) {
      if (!B[k].length) continue;
      let g = new T.BufferGeometry();
      g.setAttribute('position', new T.Float32BufferAttribute(B[k], 3));
      try { if (U && U.toCreasedNormals) g = U.toCreasedNormals(g, Math.PI / 5); else g.computeVertexNormals(); }
      catch (e) { g.computeVertexNormals(); }
      const pos = g.attributes.position, uv = new Float32Array(pos.count * 2);
      const a = new T.Vector3(), b = new T.Vector3(), c = new T.Vector3(), nn = new T.Vector3();
      for (let i = 0; i < pos.count; i += 3) {
        a.fromBufferAttribute(pos, i); b.fromBufferAttribute(pos, i + 1); c.fromBufferAttribute(pos, i + 2);
        nn.subVectors(c, b).cross(a.clone().sub(b)); const ax = Math.abs(nn.x), ay = Math.abs(nn.y), az = Math.abs(nn.z);
        for (let j = 0; j < 3; j++) {
          const P = j === 0 ? a : j === 1 ? b : c; let u, w;
          if (ay >= ax && ay >= az) { u = P.x; w = P.z; } else if (az >= ax) { u = P.x; w = P.y; } else { u = P.z; w = P.y; }
          uv[(i + j) * 2] = u / 26; uv[(i + j) * 2 + 1] = w / 26;
        }
      }
      g.setAttribute('uv', new T.BufferAttribute(uv, 2));
      g.computeBoundingBox();
      const ctr = new T.Vector3(); g.boundingBox.getCenter(ctr);
      out[k] = { g, ctr, edges: null };
    }
    return out;
  })());

  function carbonTex(T) {
    const c = document.createElement('canvas'); c.width = c.height = 512; const x = c.getContext('2d');
    x.fillStyle = '#070708'; x.fillRect(0, 0, 512, 512);
    const t = 32;
    for (let i = 0; i < 16; i++) for (let j = 0; j < 16; j++) {
      const hz = ((i + j) % 4) < 2, X0 = i * t, Y0 = j * t;
      const g = hz ? x.createLinearGradient(X0, Y0, X0, Y0 + t) : x.createLinearGradient(X0, Y0, X0 + t, Y0);
      g.addColorStop(0, '#0e0f11'); g.addColorStop(0.5, hz ? '#46494e' : '#26282c'); g.addColorStop(1, '#0e0f11');
      x.fillStyle = g; x.fillRect(X0 + 0.8, Y0 + 0.8, t - 1.6, t - 1.6);
      x.strokeStyle = 'rgba(255,255,255,0.05)'; x.lineWidth = 1;
      for (let k = 4; k < t; k += 5) { x.beginPath(); if (hz) { x.moveTo(X0 + 1, Y0 + k); x.lineTo(X0 + t - 1, Y0 + k); } else { x.moveTo(X0 + k, Y0 + 1); x.lineTo(X0 + k, Y0 + t - 1); } x.stroke(); }
    }
    const tx = new T.CanvasTexture(c); tx.wrapS = tx.wrapT = T.RepeatWrapping; tx.colorSpace = T.SRGBColorSpace; tx.anisotropy = 8;
    return tx;
  }

  /* ---------- <hermes-drone> ---------- */
  class HermesDrone extends HxBase {
    async start() {
      const tok = (this._tok = (this._tok || 0) + 1);
      const src = this.getAttribute('src');
      const { T, Room } = await three(); const P = await geo(src ? new URL(src, document.baseURI).href : STL);
      if (!this._on || tok !== this._tok) return;
      const mode = this.getAttribute('mode') || 'turntable';
      const R = new T.WebGLRenderer({ antialias: true, alpha: true });
      R.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
      R.toneMapping = T.ACESFilmicToneMapping; R.toneMappingExposure = 1.05; R.outputColorSpace = T.SRGBColorSpace;
      R.localClippingEnabled = true;
      Object.assign(R.domElement.style, { position: 'absolute', inset: '0', width: '100%', height: '100%' });
      this.appendChild(R.domElement);
      const S = new T.Scene();
      if (Room) { const pm = new T.PMREMGenerator(R); S.environment = pm.fromScene(new Room(), 0.04).texture; S.environmentIntensity = 0.55; }
      const k1 = new T.DirectionalLight(0xffffff, 2.2); k1.position.set(-300, 700, 500); S.add(k1);
      const k2 = new T.DirectionalLight(0xdfe8ff, 1.6); k2.position.set(600, 200, -700); S.add(k2);
      S.add(new T.AmbientLight(0xffffff, 0.12));
      const tex = carbonTex(T);
      const M = {
        carbon: new T.MeshPhysicalMaterial({ map: tex, color: 0xffffff, roughness: 0.36, metalness: 0.3, clearcoat: 1, clearcoatRoughness: 0.07 }),
        printed: new T.MeshStandardMaterial({ color: 0x34373c, roughness: 0.62, metalness: 0.15 }),
        dark: new T.MeshStandardMaterial({ color: 0x0f1114, roughness: 0.7, metalness: 0.1, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 }),
        pod: new T.MeshStandardMaterial({ color: 0x8a9098, roughness: 0.5, metalness: 0.3 }),
      };
      const G = new T.Group(); S.add(G);
      const nodes = {};
      const eMat = new T.ShaderMaterial({
        uniforms: { op: { value: mode === 'bli' ? 0.9 : 0.16 } }, transparent: true, depthWrite: false, blending: T.AdditiveBlending, side: T.DoubleSide,
        vertexShader: 'varying vec3 vN; varying vec3 vV; void main(){ vec4 mv = modelViewMatrix*vec4(position,1.0); vN = normalize(normalMatrix*normal); vV = normalize(-mv.xyz); gl_Position = projectionMatrix*mv; }',
        fragmentShader: 'uniform float op; varying vec3 vN; varying vec3 vV; void main(){ float f = pow(1.0-abs(dot(normalize(vN),normalize(vV))), 2.4); gl_FragColor = vec4(vec3(0.9,0.94,1.0)*(0.04+f)*op, 1.0); }',
      });
      M.fres = eMat;
      let clipA, clipB, clipC;
      if (mode === 'cfrp') { clipA = new T.Plane(new T.Vector3(-1, 0, 0), -400); clipB = new T.Plane(new T.Vector3(-1, 0, 0), -400); clipC = new T.Plane(new T.Vector3(1, 0, 0), 400); }
      const band = mode === 'cfrp' ? new T.MeshBasicMaterial({ color: 0xffffff, clippingPlanes: [clipB, clipC], side: T.DoubleSide }) : null;
      for (const k in P) {
        const node = new T.Group(); const holder = new T.Group(); node.add(holder);
        const add = (mat, ro) => { const m = new T.Mesh(P[k].g, mat); if (ro != null) m.renderOrder = ro; holder.add(m); return m; };
        if (mode === 'fly' || mode === 'turntable' || mode === 'reveal') add(k === 'C' ? M.pod : M.carbon);
        else if (mode === 'explode') add(k === 'C' ? M.pod : (k === 'L' ? M.printed : M.carbon));
        else if (mode === 'bli') { add(M.dark); add(eMat, 2); }
        else if (mode === 'wire') { add(eMat); }
        else if (mode === 'cfrp') {
          add(M.printed);
          const cm = M.carbon.clone(); cm.clippingPlanes = [clipA]; cm.polygonOffset = true; cm.polygonOffsetFactor = -2; cm.polygonOffsetUnits = -2; add(cm, 2);
          add(band, 3);
        }
        if (k === 'HR' || k === 'HL') { node.position.set(245, 0, 0); holder.position.set(-245, 0, 0); }
        G.add(node); nodes[k] = node;
      }
      let cam;
      const persp = mode !== 'bli';
      if (persp) { cam = new T.PerspectiveCamera(mode === 'explode' ? 30 : 26, 1, 10, 20000); }
      else { cam = new T.OrthographicCamera(-1, 1, 1, -1, 1, 6000); cam.position.set(69, 0, 3000); cam.lookAt(69, 0, 0); }
      let flow = null;
      if (mode === 'reveal') {
        const N = 320, pos = new Float32Array(N * 6), seed = [];
        for (let i = 0; i < N; i++) { let th; do { th = Math.random() * Math.PI * 2; } while (Math.abs(Math.sin(th)) < 0.18); seed.push([Math.random() * 1500 - 750, 25 + Math.pow(Math.random(), 0.8) * 260, th, 40 + Math.random() * 70]); }
        const lg = new T.BufferGeometry(); lg.setAttribute('position', new T.BufferAttribute(pos, 3));
        flow = { N, pos, seed, mat: new T.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0, blending: T.AdditiveBlending, depthWrite: false }) };
        flow.obj = new T.LineSegments(lg, flow.mat); G.add(flow.obj);
        flow.rad = (xw) => { const m = xw + 356; if (m < 0 || m > 760) return 0; if (m < 205) return 44 * Math.pow(1 - Math.pow(1 - m / 205, 2), 0.75); if (m < 426) return 44 + 6 * (m - 205) / 221; if (m < 713) return 55; return 55 * Math.exp(-(m - 713) / 40); };
      }
      let lines;
      if (mode === 'fly') {
        const N = 170, pos = new Float32Array(N * 6); lines = { N, pos, seed: [] };
        for (let i = 0; i < N; i++) lines.seed.push([Math.random() * 3600 - 1800, Math.random() * 1100 - 450, Math.random() * 2200 - 1400, 60 + Math.random() * 220]);
        const lg = new T.BufferGeometry(); lg.setAttribute('position', new T.BufferAttribute(pos, 3));
        lines.obj = new T.LineSegments(lg, new T.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.16 })); S.add(lines.obj);
      }
      let overlay = null, labels = [];
      if (mode === 'explode') {
        overlay = document.createElement('div'); Object.assign(overlay.style, { position: 'absolute', inset: '0', pointerEvents: 'none' }); this.appendChild(overlay);
        for (const k in PARTS) if (PARTS[k].label && P[k]) {
          const d = document.createElement('div');
          Object.assign(d.style, { position: 'absolute', left: '0', top: '0', font: '24px ' + MONO, letterSpacing: '0.12em', color: '#e9ecef', whiteSpace: 'nowrap', display: 'flex', alignItems: 'center', gap: '12px' });
          d.innerHTML = '<span style="width:9px;height:9px;border:1.5px solid #e9ecef;transform:rotate(45deg);display:block"></span><span></span>';
          d.lastChild.textContent = PARTS[k].label; overlay.appendChild(d); labels.push({ k, d });
        }
      }
      let bliCv = null, bli = null;
      if (mode === 'bli') { bliCv = document.createElement('canvas'); Object.assign(bliCv.style, { position: 'absolute', inset: '0', width: '100%', height: '100%' }); this.appendChild(bliCv); bli = makeBli(); }
      this._ctx = { R, S, tex, M, eMat, band, bliCv, overlay };
      const shift = parseFloat(this.getAttribute('shift') || '0');
      const t0 = performance.now(); let last = t0;
      const v3 = new T.Vector3();
      let sc = this.scrollP || 0;
      const loop = (now) => {
        if (!this._on || tok !== this._tok) return;
        const t = (now - t0) / 1000, dt = Math.min(0.05, (now - last) / 1000); last = now;
        sc += ((this.scrollP || 0) - sc) * Math.min(1, dt * 6);
        const w = this.clientWidth, h = this.clientHeight;
        if (this._w !== w || this._h !== h) {
          this._w = w; this._h = h; R.setSize(w, h, false);
          if (persp) { cam.aspect = w / h; if (shift) cam.setViewOffset(w, h, -shift * w, 0, w, h); cam.updateProjectionMatrix(); }
          else { const W = 585, H = W * h / w; cam.left = -W; cam.right = W; cam.top = H; cam.bottom = -H; cam.updateProjectionMatrix(); }
          if (bliCv) { bliCv.width = w * 2; bliCv.height = h * 2; }
        }
        let elev = 0;
        if (mode === 'fly') {
          const px = Math.sin(t * 0.31) * 150, py = Math.sin(t * 0.53) * 50 + 10, pz = Math.sin(t * 0.23) * 200;
          const dz = Math.cos(t * 0.23) * 0.23 * 200, dy = Math.cos(t * 0.53) * 0.53 * 50;
          // Scroll: the aircraft banks away and climbs out of frame as the hero scrolls off.
          G.position.set(px + sc * 900, py + sc * 260, pz - sc * 500);
          G.rotation.set(-dz * 0.011 + Math.sin(t * 1.3) * 0.03 - sc * 1.1, dz * 0.0035 + sc * 0.7, -dy * 0.012 + sc * 0.35);
          elev = Math.sin(t * 0.9) * 0.18;
          cam.position.set(-900, 340, 1200); cam.lookAt(0, 0, 0);
          const L = lines;
          for (let i = 0; i < L.N; i++) { const s = L.seed[i]; s[0] += dt * 2400; if (s[0] > 1800) s[0] -= 3600; L.pos.set([s[0], s[1], s[2], s[0] - s[3], s[1], s[2]], i * 6); }
          L.obj.geometry.attributes.position.needsUpdate = true;
        } else if (mode === 'reveal') {
          const k = ss((t - 3.4) / 3.4), D = parseFloat(this.getAttribute('dist') || '1677');
          const fl = ss((t - 6.2) / 2);
          G.position.set(Math.sin(t * 0.31) * 60 * fl, Math.sin(t * 0.53) * 26 * fl, Math.sin(t * 0.23) * 90 * fl);
          G.rotation.set(Math.sin(t * 0.4) * 0.16 * fl, 0, Math.sin(t * 0.53) * 0.05 * fl);
          elev = Math.sin(t * 0.9) * 0.15 * fl;
          cam.position.set(-900 * k, D * (1 - k) + 380 * k, 0.01 + 1150 * k);
          cam.up.set(0, k, -(1 - k)).normalize(); cam.lookAt(0, 0, 0);
          flow.mat.opacity = 0.42 * ss((t - 5) / 2);
          for (let i = 0; i < flow.N; i++) {
            const sd = flow.seed[i]; sd[0] += dt * 1100; if (sd[0] > 760) sd[0] -= 1520;
            const xa = sd[0], xb = xa - sd[3], c = Math.cos(sd[2]), sn = Math.sin(sd[2]);
            const ra = Math.sqrt(sd[1] * sd[1] + Math.pow(flow.rad(xa), 2)), rb = Math.sqrt(sd[1] * sd[1] + Math.pow(flow.rad(xb), 2));
            flow.pos.set([xa, ra * sn, ra * c, xb, rb * sn, rb * c], i * 6);
          }
          flow.obj.geometry.attributes.position.needsUpdate = true;
        } else if (mode === 'turntable' || mode === 'wire') {
          // Scroll turns the model; time adds a slow idle spin on top.
          G.rotation.set(sc * 0.5, t * 0.12 + sc * Math.PI * 1.6, 0); G.position.y = Math.sin(t * 0.8) * 8;
          elev = Math.sin(t * 0.7) * 0.25;
          cam.position.set(-620, 330, 760); cam.lookAt(0, -10, 0);
        } else if (mode === 'cfrp') {
          const cyc = t % 11; let c;
          if (cyc < 4.5) c = -400 + 800 * ss(cyc / 4.5); else if (cyc < 8) c = 400; else if (cyc < 10.5) c = 400 - 800 * ss((cyc - 8) / 2.5); else c = -400;
          clipA.constant = c; clipB.constant = c + 1; clipC.constant = -(c - 5);
          const a = -0.75 + Math.sin(t * 0.18) * 0.45;
          cam.position.set(Math.cos(a) * -1000, 380, Math.sin(a) * -1000 * -1); cam.lookAt(0, -10, 0);
        } else if (mode === 'explode') {
          const cyc = t % 11; let e;
          if (cyc < 1.2) e = 0; else if (cyc < 3.4) e = ss((cyc - 1.2) / 2.2); else if (cyc < 8.2) e = 1; else if (cyc < 10.4) e = 1 - ss((cyc - 8.2) / 2.2); else e = 0;
          for (const k in nodes) { const o = PARTS[k].off, base = (k === 'HR' || k === 'HL') ? 245 : 0; nodes[k].position.set(base + o[0] * e, o[1] * e, o[2] * e); }
          G.rotation.set(0, 0, 0);
          cam.position.set(-260 + Math.sin(t * 0.14) * 260, 900, 1400); cam.lookAt(70, -40, 0);
          cam.updateMatrixWorld();
          for (const L of labels) {
            const p = P[L.k].ctr, o = PARTS[L.k].off;
            v3.set(p.x + o[0] * e, p.y + o[1] * e + 20, p.z + o[2] * e).project(cam);
            const sx = (v3.x * 0.5 + 0.5) * w, sy = (-v3.y * 0.5 + 0.5) * h;
            L.d.style.transform = `translate(${sx - 6}px, ${sy - 14}px)`; L.d.style.opacity = clamp((e - 0.55) / 0.35, 0, 1);
          }
        }
        if (nodes.HR) { nodes.HR.rotation.z = elev; nodes.HL.rotation.z = -elev * (mode === 'fly' ? 1 : -1); }
        R.render(S, cam);
        if (bli) bli(bliCv, w, h, dt, t);
        this._raf = requestAnimationFrame(loop);
      };
      this._raf = requestAnimationFrame(loop);
    }
    stop() {
      this._tok = (this._tok || 0) + 1; cancelAnimationFrame(this._raf); this._w = 0;
      const c = this._ctx; if (!c) return; this._ctx = null;
      try { c.tex.dispose(); Object.values(c.M).forEach((m) => m.dispose()); c.R.dispose(); c.R.forceContextLoss(); } catch (e) {}
      c.R.domElement.remove(); if (c.bliCv) c.bliCv.remove(); if (c.overlay) c.overlay.remove();
    }
  }

  /* BLI particle field (side view, mm). Ortho view spans x_mm 425 ± 585. */
  function makeBli() {
    const zt = (x) => {
      if (x < 0) return 0;
      if (x < 205) return 37 * Math.pow(1 - Math.pow(1 - x / 205, 2), 0.75);
      if (x < 362) return 37;
      if (x < 410) return 37 - 7 * (x - 362) / 48;
      if (x < 440) return 30 + 27 * ss((x - 410) / 30);
      if (x < 625) return 57;
      if (x <= 713) return 57 - 18 * (x - 625) / 88;
      return 39 * Math.exp(-(x - 713) / 60);
    };
    const f = (x, q) => q + zt(x) * Math.exp(-q / 120);
    const QI = 21.7, U = 760, N = 760;
    const ps = [];
    const spawn = (p, init) => { p.x = init ? -170 + Math.random() * 1180 : -170 - Math.random() * 120; p.q = Math.pow(Math.random(), 1.7) * 175; p.s = Math.random() < 0.5 ? 1 : -1; p.m = 0; p.j = 0; if (init && p.x > 420 && p.q < QI) { p.m = p.x > 713 ? 2 : 1; } };
    for (let i = 0; i < N; i++) { const p = {}; spawn(p, true); ps.push(p); }
    return (cv, w, h, dt) => {
      const x = cv.getContext('2d'); x.setTransform(2, 0, 0, 2, 0, 0); x.clearRect(0, 0, w, h);
      const W = 585, H = W * h / w, sx = (m) => (m - 425 + W) / (2 * W) * w, sy = (z) => h / 2 - z / H * h / 2;
      x.lineCap = 'round';
      for (const p of ps) {
        let u, z, a, lw = 1.4;
        if (p.m === 0) {
          z = f(p.x, p.q); const s = zt(p.x), d = z - s, dl = 6 + 0.05 * Math.max(0, p.x);
          u = (p.x >= 0 && p.x <= 760 && d < dl) ? U * (0.22 + 0.78 * Math.pow(Math.max(0, d) / dl, 0.5)) : U;
          a = p.q < QI ? 0.85 : 0.22 + 0.12 * (1 - p.q / 175); if (p.q < QI) lw = 2;
          if (p.x >= 420 && p.q < QI) p.m = 1;
        } else if (p.m === 1) {
          u = U * 1.15; const k = clamp((p.x - 420) / 293, 0, 1); z = (30 + (p.q / QI) * 20) * (1 - k) + (p.q / QI) * 34 * k; a = 0.32; lw = 1.2;
          if (p.x >= 713) p.m = 2;
        } else { u = U * 2.5; z = (p.q / QI) * 34; a = 0.95; lw = 2.2; }
        p.x += u * dt;
        if (p.x > 1030) spawn(p, false);
        const len = u * 0.045;
        x.strokeStyle = `rgba(236,240,244,${a})`; x.lineWidth = lw;
        x.beginPath(); x.moveTo(sx(p.x - len), sy(p.s * z)); x.lineTo(sx(p.x), sy(p.s * z)); x.stroke();
      }
      x.setLineDash([6, 8]); x.strokeStyle = 'rgba(236,240,244,0.5)'; x.lineWidth = 1.2;
      x.beginPath(); x.moveTo(sx(426), sy(-120)); x.lineTo(sx(426), sy(120)); x.stroke(); x.setLineDash([]);
      x.fillStyle = 'rgba(236,240,244,0.85)'; x.font = '24px ' + MONO; x.fillText('LIP  x 426', sx(426) + 12, sy(110));
    };
  }

  /* ---------- <hermes-morph>: AI concept sketches morphing ---------- */
  const CONCEPTS = [['C1', 'STILETTO', 'SPEED-FIRST'], ['C2', 'BLADE', 'SPEED-FIRST'], ['C3', 'SPEARHEAD', 'SPEED-FIRST'], ['C4', 'FISHBED-T', 'BALANCED'], ['C5', 'CANARD-DELTA', 'BALANCED'], ['C6', 'XL-CHINE', 'GOOD AT BOTH'], ['C7', 'SWAN-FOLD', 'GOOD AT BOTH'], ['C8', 'SENTINEL', 'STABILITY-FIRST'], ['C9', 'PRANDTL-BOX', 'STABILITY-FIRST'], ['C10', 'HALO', 'STABILITY-FIRST']];
  class HermesMorph extends HxBase {
    start() {
      const root = document.createElement('div'); Object.assign(root.style, { position: 'absolute', inset: '0' }); this.appendChild(root); this._root = root;
      const stage = document.createElement('div'); Object.assign(stage.style, { position: 'absolute', left: '0', right: '0', top: '0', bottom: '120px' }); root.appendChild(stage);
      this.imgs = CONCEPTS.map((c) => { const i = new Image(); i.src = 'assets/pf_' + c[0] + '.png'; Object.assign(i.style, { position: 'absolute', inset: '0', width: '100%', height: '100%', objectFit: 'contain', opacity: '0' }); stage.appendChild(i); return i; });
      const scan = document.createElement('div'); Object.assign(scan.style, { position: 'absolute', left: '0', right: '0', height: '2px', background: 'linear-gradient(90deg,transparent,rgba(240,244,248,.85) 20%,rgba(240,244,248,.85) 80%,transparent)', boxShadow: '0 0 18px rgba(240,244,248,.35)', opacity: '0' }); stage.appendChild(scan); this.scan = scan;
      const gen = document.createElement('div'); Object.assign(gen.style, { position: 'absolute', right: '0', top: '0', font: '24px ' + MONO, color: '#7d858e', letterSpacing: '0.16em' }); stage.appendChild(gen); this.gen = gen;
      const bar = document.createElement('div'); Object.assign(bar.style, { position: 'absolute', left: '0', right: '0', bottom: '0', height: '104px', display: 'flex', flexDirection: 'column', gap: '18px' }); root.appendChild(bar);
      const row = document.createElement('div'); Object.assign(row.style, { display: 'flex', alignItems: 'baseline', gap: '28px' }); bar.appendChild(row);
      this.nm = document.createElement('div'); Object.assign(this.nm.style, { font: '40px Michroma, sans-serif', color: '#f1f3f5', letterSpacing: '0.06em' }); row.appendChild(this.nm);
      this.fam = document.createElement('div'); Object.assign(this.fam.style, { font: '24px ' + MONO, color: '#8a929b', letterSpacing: '0.18em' }); row.appendChild(this.fam);
      this.sel = document.createElement('div'); Object.assign(this.sel.style, { font: '24px ' + MONO, color: '#050607', background: '#f1f3f5', padding: '4px 12px', letterSpacing: '0.18em', opacity: '0', transition: 'opacity .3s' }); this.sel.textContent = 'SELECTED'; row.appendChild(this.sel);
      const ticks = document.createElement('div'); Object.assign(ticks.style, { display: 'flex', gap: '10px' }); bar.appendChild(ticks);
      this.ticks = CONCEPTS.map(() => { const d = document.createElement('div'); Object.assign(d.style, { flex: '1', height: '3px', background: 'rgba(240,244,248,.15)', transition: 'background .3s' }); ticks.appendChild(d); return d; });
      const t0 = performance.now(), PER = 2.8, TR = 0.9;
      let lastCur = -1;
      const loop = (now) => {
        if (!this._on) return;
        const t = (now - t0) / 1000, idx = Math.floor(t / PER) % 10, ph = t % PER, nx = (idx + 1) % 10;
        const k = ss((ph - (PER - TR)) / TR), p = (k * 100).toFixed(2);
        this.imgs.forEach((im, i) => {
          if (i === idx) { im.style.opacity = '1'; im.style.clipPath = k > 0 ? 'inset(' + p + '% 0 0 0)' : 'none'; }
          else if (i === nx && k > 0) { im.style.opacity = '1'; im.style.clipPath = 'inset(0 0 ' + (100 - k * 100).toFixed(2) + '% 0)'; }
          else im.style.opacity = '0';
        });
        this.scan.style.opacity = k > 0 && k < 1 ? '1' : '0'; this.scan.style.top = p + '%';
        const cur = k > 0.5 ? nx : idx;
        if (cur !== lastCur) {
          lastCur = cur;
          this.nm.textContent = CONCEPTS[cur][0] + '  ' + CONCEPTS[cur][1]; this.fam.textContent = CONCEPTS[cur][2];
          this.gen.textContent = 'CONCEPT ' + String(cur + 1).padStart(2, '0') + ' / 10';
          this.sel.style.opacity = cur === 2 ? '1' : '0';
          this.ticks.forEach((d, i) => (d.style.background = i === cur ? '#f1f3f5' : 'rgba(240,244,248,.15)'));
        }
        this._raf = requestAnimationFrame(loop);
      };
      this._raf = requestAnimationFrame(loop);
    }
    stop() { cancelAnimationFrame(this._raf); if (this._root) this._root.remove(); this._root = null; }
  }

  /* ---------- <hermes-vortex>: chine vortex, front section at x 330 ---------- */
  class HermesVortex extends Hx2D {
    setup() {
      this.ps = []; for (let i = 0; i < 520; i++) this.ps.push(this.np({}, true));
    }
    np(p, init) { p.side = Math.random() < 0.5 ? 1 : -1; p.r = 34 * (init ? Math.random() : 1) + 2; p.th = (init ? Math.random() * 6.28 : 3.6); p.jit = Math.random(); return p; }
    draw(t, w, h) {
      const x = this.x, s = Math.min(w / 330, h / 240), cx = w / 2, cy = h * 0.56;
      const X = (y) => cx + y * s, Y = (z) => cy - z * s;
      x.globalCompositeOperation = 'destination-out'; x.fillStyle = 'rgba(0,0,0,0.22)'; x.fillRect(0, 0, w, h); x.globalCompositeOperation = 'source-over';
      const dt = 1 / 60;
      for (const p of this.ps) {
        const om = 2.4 + 60 / (p.r * p.r * 0.06 + 4);
        p.th += om * dt; p.r -= dt * (2.2 + p.jit * 2);
        if (p.r < 1.5) this.np(p, false);
        const coreY = 66 + Math.sin(t * 0.7) * 2, coreZ = 24;
        const yy = p.side * (coreY + Math.cos(p.th) * p.r), zz = coreZ + Math.sin(p.th) * p.r * 0.85;
        x.fillStyle = `rgba(236,240,244,${0.25 + 0.6 * (1 - p.r / 36)})`;
        x.fillRect(X(yy) - 1.2, Y(zz) - 1.2, 2.4, 2.4);
      }
      // sheet from chine edge to core
      x.lineWidth = 1.2; x.strokeStyle = 'rgba(236,240,244,0.35)';
      for (const sd of [1, -1]) { x.beginPath(); for (let a = 0; a <= 1; a += 0.05) { const th = 3.6 + a * 5, r = 34 * (1 - a) + 2; const yy = sd * (66 + Math.cos(th) * r), zz = 24 + Math.sin(th) * r * 0.85; a === 0 ? x.moveTo(X(sd * 83), Y(0)) : x.lineTo(X(yy), Y(zz)); } x.stroke(); }
      x.setLineDash([8, 10]); x.strokeStyle = 'rgba(236,240,244,0.28)'; x.lineWidth = 1.2;
      x.beginPath(); x.moveTo(0, Y(0)); x.lineTo(w, Y(0)); x.stroke();
      x.beginPath(); x.arc(X(0), Y(0), 57 * s, 0, Math.PI * 2); x.stroke();
      x.beginPath(); x.moveTo(X(-220), Y(3)); x.lineTo(X(-60), Y(10)); x.moveTo(X(220), Y(3)); x.lineTo(X(60), Y(10)); x.stroke();
      x.setLineDash([]);
      const pulse = 0.45 + 0.4 * Math.sin(t * 2.4);
      x.strokeStyle = `rgba(236,240,244,${pulse})`; x.lineWidth = 3; x.beginPath(); x.arc(X(0), Y(0), 52 * s, Math.PI * 1.1, Math.PI * 1.9); x.stroke();
      // body section (superellipse n=2.5) + chines
      x.beginPath();
      for (let i = 0; i <= 64; i++) { const a = i / 64 * Math.PI * 2, c = Math.cos(a), sn = Math.sin(a); const yy = 47 * Math.sign(c) * Math.pow(Math.abs(c), 0.8), zz = 37 * Math.sign(sn) * Math.pow(Math.abs(sn), 0.8); i ? x.lineTo(X(yy), Y(zz)) : x.moveTo(X(yy), Y(zz)); }
      x.closePath(); x.fillStyle = '#0c0e11'; x.fill(); x.strokeStyle = '#e9ecef'; x.lineWidth = 2; x.stroke();
      for (const sd of [1, -1]) { x.beginPath(); x.moveTo(X(sd * 44), Y(7)); x.lineTo(X(sd * 83), Y(0)); x.lineTo(X(sd * 44), Y(-7)); x.closePath(); x.fillStyle = '#0c0e11'; x.fill(); x.stroke(); }
      x.fillStyle = 'rgba(236,240,244,0.7)'; x.font = '24px ' + MONO;
      x.fillText('z = 0  SPLITTER PLANE', 16, Y(0) - 14);
      x.fillText('UPPER INLET  Ø104', X(0) - 130, Y(52) - 26);
      x.fillText('CHINE EDGE', X(83) + 14, Y(0) + 34);
    }
  }

  /* ---------- <hermes-airfoil>: NACA 64A009 root / kink / tip to scale ---------- */
  const N64 = [[0, 0], [0.5, .804], [0.75, .969], [1.25, 1.225], [2.5, 1.688], [5, 2.327], [7.5, 2.805], [10, 3.199], [15, 3.813], [20, 4.272], [25, 4.606], [30, 4.837], [35, 4.968], [40, 5.002], [45, 4.937], [50, 4.781], [55, 4.541], [60, 4.231], [65, 3.861], [70, 3.415], [75, 2.927], [80, 2.405], [85, 1.827], [90, 1.245], [95, .678], [100, .021]];
  const yt = (xc) => { if (xc <= 0 || xc >= 100) return 0; for (let i = 1; i < N64.length; i++) if (xc <= N64[i][0]) { const a = N64[i - 1], b = N64[i]; return (a[1] + (b[1] - a[1]) * (xc - a[0]) / (b[0] - a[0])) * 0.9; } return 0; };
  class HermesAirfoil extends Hx2D {
    draw(t, w, h) {
      const x = this.x; x.clearRect(0, 0, w, h);
      const s = (w - 40) / 520, X = (m) => 20 + (m - 150) * s;
      const secs = [['ROOT  c 462', 180, 462, h * 0.27, 0], ['KINK  c 245', 397, 245, h * 0.62, 0.5], ['TIP  c 78', 563.1, 77.9, h * 0.86, 0.9]];
      // streamlines around root
      const R = secs[0];
      x.lineWidth = 1.3;
      for (let i = 1; i <= 4; i++) for (const sd of [1, -1]) {
        x.setLineDash([18, 16]); x.lineDashOffset = -t * 90 * (1 + i * 0.08);
        x.strokeStyle = `rgba(236,240,244,${0.32 - i * 0.05})`;
        x.beginPath();
        for (let m = 150; m <= 670; m += 4) { const xc = (m - R[1]) / R[2] * 100; const z = (i * 16 + yt(xc) * R[2] / 100 * (1.25 - i * 0.18)); const py = R[3] - sd * z * s; m === 150 ? x.moveTo(X(m), py) : x.lineTo(X(m), py); }
        x.stroke();
      }
      x.setLineDash([]);
      for (const [lab, le, c, cy, d0] of secs) {
        const k = ss((t - d0) / 1.6);
        if (k <= 0) continue;
        const pts = [];
        for (let i = N64.length - 1; i >= 0; i--) pts.push([N64[i][0], 1]);
        for (let i = 1; i < N64.length; i++) pts.push([N64[i][0], -1]);
        const n = Math.max(2, Math.floor(pts.length * k));
        x.beginPath();
        for (let i = 0; i < n; i++) { const [xc, sd] = pts[i]; const px = X(le + c * xc / 100), py = cy - sd * yt(xc) * c / 100 * s; i ? x.lineTo(px, py) : x.moveTo(px, py); }
        if (k >= 1) { x.closePath(); x.fillStyle = 'rgba(236,240,244,0.06)'; x.fill(); }
        x.strokeStyle = '#eef1f4'; x.lineWidth = 2; x.stroke();
        const kk = ss((t - d0 - 1.4) / 0.6);
        if (kk > 0) {
          x.globalAlpha = kk;
          x.setLineDash([6, 8]); x.strokeStyle = 'rgba(236,240,244,0.45)'; x.lineWidth = 1;
          x.beginPath(); x.moveTo(X(le) - 10, cy); x.lineTo(X(le + c) + 10, cy); x.stroke();
          const xm = X(le + c * 0.4), hm = yt(40) * c / 100 * s; x.beginPath(); x.moveTo(xm, cy - hm - 14); x.lineTo(xm, cy + hm + 14); x.stroke(); x.setLineDash([]);
          for (const [sx, sd] of [[500, 8], [580, 6]]) if (sx > le + 4 && sx < le + c - 4) { x.beginPath(); x.arc(X(sx), cy, sd / 2 * s, 0, Math.PI * 2); x.fillStyle = '#eef1f4'; x.fill(); }
          x.fillStyle = 'rgba(236,240,244,0.85)'; x.font = '24px ' + MONO; x.fillText(lab, 20, cy - Math.max(30, yt(40) * c / 100 * s + 24));
          x.globalAlpha = 1;
        }
      }
    }
  }

  /* ---------- <hermes-cg>: planform, masses, CG / NP / static margin ---------- */
  class HermesCG extends Hx2D {
    draw(t, w, h) {
      const x = this.x; x.clearRect(0, 0, w, h);
      const s = Math.min(w / 800, (h - 60) / 470), ox = 30 + 40 * s, cy = h / 2 + 10;
      const X = (m) => ox + m * s, Y = (y) => cy - y * s;
      const bw = (m) => m < 205 ? 47 * Math.pow(Math.max(0, 1 - Math.pow(1 - m / 205, 2)), 0.75) : m < 362 ? 47 : m < 426 ? 47 - 12 * (m - 362) / 64 : m < 625 ? 57 : 57 - 18 * (m - 625) / 88;
      const top = []; for (let m = 0; m <= 223; m += 6) top.push([m, bw(m)]);
      top.push([228, 52], [397, 103], [563.1, 220], [642, 220], [642, 57], [713, 39]);
      const path = top.concat([[713, -39]], top.slice().reverse().map(([a, b]) => [a, -b]));
      let L = 0; const seg = [0]; for (let i = 1; i < path.length; i++) { L += Math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]); seg.push(L); }
      const k = ss(t / 1.8), lim = L * k;
      x.beginPath(); x.moveTo(X(path[0][0]), Y(path[0][1]));
      for (let i = 1; i < path.length; i++) { if (seg[i] <= lim) x.lineTo(X(path[i][0]), Y(path[i][1])); else { const f = (lim - seg[i - 1]) / (seg[i] - seg[i - 1]); x.lineTo(X(path[i - 1][0] + (path[i][0] - path[i - 1][0]) * f), Y(path[i - 1][1] + (path[i][1] - path[i - 1][1]) * f)); break; } }
      if (k >= 1) { x.closePath(); x.fillStyle = 'rgba(236,240,244,0.04)'; x.fill(); }
      x.strokeStyle = '#eef1f4'; x.lineWidth = 2; x.stroke();
      const a1 = ss((t - 1.4) / 0.8);
      if (a1 > 0) {
        x.globalAlpha = a1; x.setLineDash([6, 8]); x.strokeStyle = 'rgba(236,240,244,0.35)'; x.lineWidth = 1;
        x.beginPath(); for (const sd of [1, -1]) { x.moveTo(X(223), Y(sd * 47)); x.lineTo(X(362), Y(sd * 47)); x.lineTo(X(426), Y(sd * 35)); x.moveTo(X(426), Y(sd * 57)); x.lineTo(X(625), Y(sd * 57)); } x.stroke();
        for (const sd of [1, -1]) x.strokeRect(X(601), Y(sd > 0 ? 210 : -100), 40 * s, 110 * s);
        x.beginPath(); x.moveTo(X(500), Y(150)); x.lineTo(X(500), Y(-150)); x.moveTo(X(580), Y(150)); x.lineTo(X(580), Y(-150)); x.stroke();
        x.beginPath(); x.moveTo(X(-30), Y(0)); x.lineTo(X(740), Y(0)); x.stroke();
        x.setLineDash([]); x.strokeStyle = 'rgba(236,240,244,0.7)'; x.lineWidth = 1.5;
        x.beginPath(); x.moveTo(X(269), Y(64.4)); x.lineTo(X(642), Y(64.4)); x.stroke();
        x.fillStyle = 'rgba(236,240,244,0.75)'; x.font = '24px ' + MONO; x.fillText('MAC 373', X(520), Y(64.4) + 32);
        x.fillText('Ø8 SPAR x 500', X(500) - 90, Y(150) - 14);
        x.globalAlpha = 1;
      }
      const MS = [[284, 16.5, 480, 0], [284, -16.5, 480, 0.1], [578, 0, 459, 0.2], [475, 0, 205, 0.3], [313, 0, 596, 0.4], [490, 106, 358, 0.5], [490, -106, 358, 0.55], [543, 0, 344, 0.65], [666, 0, 90, 0.75], [90, 0, 153, 0.85], [165, 0, 100, 0.9]];
      for (const [mx, my, mm, d] of MS) {
        const a = ss((t - 2 - d * 1.4) / 0.5); if (a <= 0) continue;
        const r = Math.sqrt(mm) * 0.95 * s * (0.6 + 0.4 * a);
        x.beginPath(); x.arc(X(mx), Y(my), r, 0, Math.PI * 2); x.fillStyle = `rgba(236,240,244,${0.07 * a})`; x.fill(); x.strokeStyle = `rgba(236,240,244,${0.45 * a})`; x.lineWidth = 1; x.stroke();
      }
      const p1 = ss((t - 4) / 1.3), p2 = ss((t - 7.6) / 1.1);
      if (p1 > 0) {
        const cgx = 300 + (406.2 - 300) * p1 - 5.8 * p2;
        const npA = ss((t - 5.2) / 0.6);
        const r = 15;
        x.save(); x.translate(X(cgx), Y(0)); x.globalAlpha = p1;
        x.beginPath(); x.arc(0, 0, r, 0, Math.PI * 2); x.fillStyle = '#050607'; x.fill(); x.strokeStyle = '#eef1f4'; x.lineWidth = 2; x.stroke();
        x.fillStyle = '#eef1f4'; x.beginPath(); x.moveTo(0, 0); x.arc(0, 0, r, -Math.PI / 2, 0); x.closePath(); x.fill(); x.beginPath(); x.moveTo(0, 0); x.arc(0, 0, r, Math.PI / 2, Math.PI); x.closePath(); x.fill();
        x.restore();
        x.globalAlpha = p1; x.fillStyle = '#eef1f4'; x.font = '24px ' + MONO; x.fillText('CG ' + cgx.toFixed(1), X(cgx) - 70, Y(0) - 150); x.beginPath(); x.moveTo(X(cgx), Y(0) - 138); x.lineTo(X(cgx), Y(0) - 20); x.strokeStyle = 'rgba(236,240,244,.6)'; x.lineWidth = 1; x.stroke(); x.globalAlpha = 1;
        if (npA > 0) {
          x.globalAlpha = npA; const nx = X(430.2), ny = Y(0);
          x.beginPath(); x.moveTo(nx, ny - 13); x.lineTo(nx + 13, ny); x.lineTo(nx, ny + 13); x.lineTo(nx - 13, ny); x.closePath(); x.strokeStyle = '#eef1f4'; x.lineWidth = 2; x.stroke();
          x.fillStyle = '#eef1f4'; x.fillText('NP 430.2', nx + 10, ny + 130); x.beginPath(); x.moveTo(nx, ny + 20); x.lineTo(nx, ny + 104); x.strokeStyle = 'rgba(236,240,244,.6)'; x.lineWidth = 1; x.stroke();
          const by = Y(-185); x.strokeStyle = '#eef1f4'; x.lineWidth = 1.5; x.beginPath(); x.moveTo(X(cgx), by - 10); x.lineTo(X(cgx), by); x.lineTo(nx, by); x.lineTo(nx, by - 10); x.stroke();
          const sm = ((430.2 - cgx) / 373 * 100).toFixed(1);
          x.fillText('SM ' + sm + ' %', X(cgx) - 40, by + 36);
          x.globalAlpha = 1;
        }
      }
      const b = ss((t - 7) / 0.6);
      if (b > 0) {
        const pr = (t * 1.2) % 1;
        x.globalAlpha = b; x.beginPath(); x.arc(X(106), Y(0), 9, 0, Math.PI * 2); x.fillStyle = '#eef1f4'; x.fill();
        x.beginPath(); x.arc(X(106), Y(0), 9 + pr * 30, 0, Math.PI * 2); x.strokeStyle = `rgba(236,240,244,${1 - pr})`; x.lineWidth = 1.5; x.stroke();
        x.fillStyle = '#eef1f4'; x.fillText('+86 g', X(106) - 30, Y(0) - 40); x.globalAlpha = 1;
      }
    }
  }


  /* ---------- <hermes-evo from="p1" to="p2" reveal>: prototype planform morph, true scale ---------- */
  const mirror = (half) => half.concat(half.slice(0, -1).reverse().slice(0, -1).map(([x, y]) => [x, -y]));
  const ogive = (L, R, n) => { const o = []; for (let i = 0; i <= n; i++) { const x = L * i / n; o.push([x, R * Math.pow(Math.max(0, 1 - Math.pow(1 - x / L, 2)), 0.75)]); } return o; };
  const SHAPES = {
    p1: { len: 575, span: 400, name: 'MANTA', half: ogive(126, 32.5, 14).concat([[255, 32.5], [339.3, 200], [422.3, 200], [428, 52.5], [485, 52.5], [520, 47], [575, 38.7], [575, 0]]) },
    p2: { len: 598, span: 400, name: 'BWB', half: ogive(60, 28, 10).concat([[120, 28], [228, 28], [232, 88], [272, 90], [292, 104], [312, 128], [334, 160], [356, 192], [368, 200], [422, 200], [426, 140], [430, 90], [440, 62], [456, 53], [510, 51], [560, 46], [598, 38], [598, 0]]) },
    sh: { len: 713, span: 440, name: 'SPEARHEAD 2.0', half: ogive(205, 47, 16).concat([[228, 52], [397, 103], [563.1, 220], [642, 220], [642, 57], [655, 57], [700, 45], [713, 39], [713, 0]]) },
  };
  function resample(poly, N) {
    const seg = [0]; for (let i = 1; i < poly.length; i++) seg.push(seg[i - 1] + Math.hypot(poly[i][0] - poly[i - 1][0], poly[i][1] - poly[i - 1][1]));
    const L = seg[seg.length - 1], out = []; let j = 1;
    for (let i = 0; i < N; i++) { const d = L * i / N; while (j < poly.length - 1 && seg[j] < d) j++; const f = (d - seg[j - 1]) / (seg[j] - seg[j - 1] || 1); out.push([poly[j - 1][0] + (poly[j][0] - poly[j - 1][0]) * f, poly[j - 1][1] + (poly[j][1] - poly[j - 1][1]) * f]); }
    return out;
  }
  const NS = 360, RS = {};
  for (const k in SHAPES) { const h = resample(SHAPES[k].half, NS / 2); RS[k] = h.concat([[SHAPES[k].half[SHAPES[k].half.length - 1][0], 0]]).concat(h.slice(1).reverse().map(([x, y]) => [x, -y])); }
  class HermesEvo extends Hx2D {
    draw(t, w, h) {
      const x = this.x; x.clearRect(0, 0, w, h);
      const from = this.getAttribute('morph-from'), to = this.getAttribute('to'), reveal = this.hasAttribute('reveal');
      const s = parseFloat(this.getAttribute('scale') || '1'), cx = w / 2, cy = h / 2;
      const X = (m) => cx + (m - 356) * s, Y = (y) => cy - y * s;
      const A = RS[to], F = from ? RS[from] : null, S = SHAPES[to];
      const k = F ? ss((t - 0.7) / 2.2) : 1, draw = F ? 1 : ss(t / 2.2);
      const fade = reveal ? 1 - ss((t - 3.6) / 1.4) : 1;
      if (fade <= 0) return;
      x.globalAlpha = fade;
      x.setLineDash([6, 8]); x.strokeStyle = 'rgba(236,240,244,0.25)'; x.lineWidth = 1;
      x.beginPath(); x.moveTo(X(-20), Y(0)); x.lineTo(X(740), Y(0)); x.stroke();
      if (F && k > 0) { x.beginPath(); F.forEach(([a, b], i) => (i ? x.lineTo(X(a), Y(b)) : x.moveTo(X(a), Y(b)))); x.closePath(); x.strokeStyle = 'rgba(236,240,244,' + (0.3 * k) + ')'; x.stroke(); }
      x.setLineDash([]);
      const n = Math.max(2, Math.floor(A.length * draw));
      x.beginPath();
      for (let i = 0; i < n; i++) { const p = A[i], q = F ? F[i] : p; const px = q[0] + (p[0] - q[0]) * k, py = q[1] + (p[1] - q[1]) * k; i ? x.lineTo(X(px), Y(py)) : x.moveTo(X(px), Y(py)); }
      if (draw >= 1) { x.closePath(); x.fillStyle = 'rgba(236,240,244,0.05)'; x.fill(); }
      x.strokeStyle = '#eef1f4'; x.lineWidth = 2.2; x.stroke();
      if (k > 0 && k < 1) {
        const i = Math.floor((t * 90) % A.length), p = A[i], q = F[i];
        x.beginPath(); x.arc(X(q[0] + (p[0] - q[0]) * k), Y(q[1] + (p[1] - q[1]) * k), 5, 0, Math.PI * 2); x.fillStyle = '#ffffff'; x.fill();
      }
      const da = ss((t - (F ? 2.9 : 2.0)) / 0.7);
      if (da > 0) {
        x.globalAlpha = da * fade; x.strokeStyle = 'rgba(236,240,244,0.6)'; x.fillStyle = 'rgba(236,240,244,0.85)'; x.lineWidth = 1; x.font = '24px ' + MONO;
        const yb = Y(-S.span / 2) + 34;
        x.beginPath(); x.moveTo(X(0), yb); x.lineTo(X(S.len), yb); x.moveTo(X(0), yb - 8); x.lineTo(X(0), yb + 8); x.moveTo(X(S.len), yb - 8); x.lineTo(X(S.len), yb + 8); x.stroke();
        x.fillText('LENGTH ' + S.len, X(S.len / 2) - 80, yb + 34);
        const xr = X(Math.max(S.len, 642)) + 40;
        x.beginPath(); x.moveTo(xr, Y(S.span / 2)); x.lineTo(xr, Y(-S.span / 2)); x.moveTo(xr - 8, Y(S.span / 2)); x.lineTo(xr + 8, Y(S.span / 2)); x.moveTo(xr - 8, Y(-S.span / 2)); x.lineTo(xr + 8, Y(-S.span / 2)); x.stroke();
        x.save(); x.translate(xr + 34, Y(0) + 60); x.rotate(-Math.PI / 2); x.fillText('SPAN ' + S.span, 0, 0); x.restore();
      }
      x.globalAlpha = 1;
    }
  }

  /* ---------- <hermes-polar>: XFLR5 NACA 64A009 polars, Re 1.3e6, Ncrit 9 ---------- */
  const POL = [[-6,-0.66,.0075,0,.97],[-4,-0.44,.006,.001,.88],[-2,-0.2,.0048,0,.8],[0,0,.0041,0,.72],[0.45,0.05,.0041,.0002,.7],[1,0.11,.0043,.001,.66],[2,0.22,.0046,.003,.52],[3,0.33,.005,.002,.18],[4,0.44,.0054,-.001,.04],[5,0.55,.0058,-.002,.02],[6,0.65,.0064,0,.015],[7,0.74,.0072,.003,.012],[8,0.83,.0085,.008,.01],[9,0.91,.0105,.015,.008],[10,0.97,.014,.028,.006],[10.5,1,.019,.038,.005],[11.5,0.95,.03,.041,.004],[12.5,0.85,.045,.035,.003],[14,0.82,.06,.02,.002],[16,0.78,.09,0,0],[20,0.7,.215,-.04,0],[25,0.8,.26,-.065,0],[30,0.9,.3,-.092,0]];
  const polAt = (a) => { for (let i = 1; i < POL.length; i++) if (a <= POL[i][0]) { const p = POL[i - 1], q = POL[i], f = (a - p[0]) / (q[0] - p[0]); return p.map((v, j) => v + (q[j] - v) * f); } return POL[POL.length - 1]; };
  class HermesPolar extends Hx2D {
    draw(t, w, h) {
      const x = this.x; x.clearRect(0, 0, w, h);
      const P = [
        { t: 'CL  vs  CD', xi: 2, yi: 1, xr: [0, 0.3], yr: [-0.7, 1.2], xs: [0, 0.1, 0.2, 0.3], ys: [-0.4, 0, 0.4, 0.8, 1.2], xl: 'CD', yl: 'CL' },
        { t: 'CL  vs  α', xi: 0, yi: 1, xr: [-6, 30], yr: [-0.7, 1.2], xs: [0, 10, 20, 30], ys: [-0.4, 0, 0.4, 0.8, 1.2], xl: 'α°', yl: 'CL' },
        { t: 'CM  vs  α', xi: 0, yi: 3, xr: [-6, 30], yr: [-0.1, 0.05], xs: [0, 10, 20, 30], ys: [-0.08, -0.04, 0, 0.04], xl: 'α°', yl: 'CM' },
        { t: 'CL  vs  XTR TOP', xi: 4, yi: 1, xr: [0, 1], yr: [-0.7, 1.2], xs: [0, 0.5, 1], ys: [-0.4, 0, 0.4, 0.8, 1.2], xl: 'XTR', yl: 'CL' },
      ];
      const top = 64, gx = 40, gy = 44, pw = (w - gx) / 2, ph = (h - top - gy) / 2;
      const cyc = 9, al = t < 2.4 ? null : -6 + 36 * (((t - 2.4) % cyc) / cyc);
      const cur = al == null ? null : polAt(al);
      x.font = '24px ' + MONO; x.fillStyle = 'rgba(236,240,244,0.9)';
      x.fillText(cur ? 'α ' + cur[0].toFixed(1).padStart(5) + '°   CL ' + cur[1].toFixed(2) + '   CD ' + cur[2].toFixed(4) + '   CM ' + cur[3].toFixed(3) : 'NACA 64A009 · RE 1.3e6 · M 0 · NCRIT 9', 0, 30);
      P.forEach((p, n) => {
        const ox = (n % 2) * (pw + gx), oy = top + Math.floor(n / 2) * (ph + gy), L = 72, B = 44;
        const X = (v) => ox + L + (v - p.xr[0]) / (p.xr[1] - p.xr[0]) * (pw - L - 34), Y = (v) => oy + ph - B - (v - p.yr[0]) / (p.yr[1] - p.yr[0]) * (ph - B - 40);
        const ap = ss((t - n * 0.15) / 0.6); x.globalAlpha = ap;
        x.strokeStyle = 'rgba(236,240,244,0.1)'; x.lineWidth = 1; x.setLineDash([4, 6]);
        p.xs.forEach((v) => { x.beginPath(); x.moveTo(X(v), Y(p.yr[0])); x.lineTo(X(v), Y(p.yr[1])); x.stroke(); });
        p.ys.forEach((v) => { x.beginPath(); x.moveTo(X(p.xr[0]), Y(v)); x.lineTo(X(p.xr[1]), Y(v)); x.stroke(); });
        x.setLineDash([]); x.strokeStyle = 'rgba(236,240,244,0.45)';
        x.beginPath(); x.moveTo(X(p.xr[0]), Y(p.yr[1])); x.lineTo(X(p.xr[0]), Y(p.yr[0])); x.lineTo(X(p.xr[1]), Y(p.yr[0])); x.stroke();
        if (p.yr[0] < 0 && p.yr[1] > 0) { x.strokeStyle = 'rgba(236,240,244,0.25)'; x.beginPath(); x.moveTo(X(p.xr[0]), Y(0)); x.lineTo(X(p.xr[1]), Y(0)); x.stroke(); }
        x.fillStyle = 'rgba(236,240,244,0.55)'; x.font = '24px ' + MONO;
        p.xs.forEach((v) => { const tw = x.measureText(String(v)).width; x.fillText(String(v), X(v) - tw / 2, oy + ph - 10); });
        p.ys.forEach((v) => x.fillText(String(v), ox, Y(v) + 8));
        x.fillStyle = '#eef1f4'; x.fillText(p.t, ox + L, oy + 26);
        const k = ss((t - 0.3 - n * 0.25) / 1.6), m = Math.max(2, Math.floor(POL.length * k));
        x.beginPath(); for (let i = 0; i < m; i++) { const r = POL[i]; i ? x.lineTo(X(r[p.xi]), Y(r[p.yi])) : x.moveTo(X(r[p.xi]), Y(r[p.yi])); }
        x.strokeStyle = '#eef1f4'; x.lineWidth = 2.4; x.stroke();
        if (cur) {
          const mx = X(cur[p.xi]), my = Y(cur[p.yi]);
          x.strokeStyle = 'rgba(236,240,244,0.35)'; x.lineWidth = 1; x.beginPath(); x.moveTo(mx, my); x.lineTo(mx, Y(p.yr[0])); x.stroke();
          x.beginPath(); x.arc(mx, my, 8, 0, Math.PI * 2); x.fillStyle = '#050607'; x.fill(); x.strokeStyle = '#ffffff'; x.lineWidth = 2.5; x.stroke();
        }
        x.globalAlpha = 1;
      });
    }
  }
  customElements.define('hermes-evo', HermesEvo);
  customElements.define('hermes-polar', HermesPolar);
  customElements.define('hermes-drone', HermesDrone);
  customElements.define('hermes-morph', HermesMorph);
  customElements.define('hermes-vortex', HermesVortex);
  customElements.define('hermes-airfoil', HermesAirfoil);
  customElements.define('hermes-cg', HermesCG);
})();
