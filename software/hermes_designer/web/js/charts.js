/* Minimal SVG plotting with clickable elements. Anything drawn with an `info` object gets a
 * data-info id; the app shows that info when it is clicked. */
(function (root) {
  'use strict';

  const registry = new Map();
  let seq = 0;
  function reg(info) { const id = 'i' + (++seq); registry.set(id, info); return id; }
  function clearRegistry() { registry.clear(); }

  const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

  function niceStep(span, n) {
    const raw = span / Math.max(1, n);
    const p = Math.pow(10, Math.floor(Math.log10(raw)));
    const f = raw / p;
    return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p;
  }
  function ticks(lo, hi, n) {
    const st = niceStep(hi - lo, n || 6);
    const out = [];
    for (let v = Math.ceil(lo / st) * st; v <= hi + st * 1e-9; v += st) out.push(Math.abs(v) < st * 1e-9 ? 0 : v);
    return out;
  }
  const tickLabel = v => {
    const a = Math.abs(v);
    if (a !== 0 && (a >= 1e5 || a < 1e-3)) return v.toExponential(0);
    return String(Number(v.toPrecision(6)));
  };

  let clipSeq = 0;
  class Plot {
    constructor(o) {
      this.w = o.w || 640; this.h = o.h || 400;
      this.m = Object.assign({ l: 60, r: o.y2 ? 60 : 16, t: 16, b: 46 }, o.m || {});
      this.x = o.x; this.y = o.y; this.y2 = o.y2;
      this.xlabel = o.xlabel || ''; this.ylabel = o.ylabel || ''; this.y2label = o.y2label || '';
      this.title = o.title || '';
      this.parts = []; this.over = []; this.series = [];
      this.clip = 'clip' + (++clipSeq);
      if (this.title) this.m.t += 16;
    }
    sx(v) { return this.m.l + (v - this.x[0]) / (this.x[1] - this.x[0]) * (this.w - this.m.l - this.m.r); }
    sy(v) { return this.h - this.m.b - (v - this.y[0]) / (this.y[1] - this.y[0]) * (this.h - this.m.t - this.m.b); }
    sy2(v) { return this.h - this.m.b - (v - this.y2[0]) / (this.y2[1] - this.y2[0]) * (this.h - this.m.t - this.m.b); }
    invx(px) { return this.x[0] + (px - this.m.l) / (this.w - this.m.l - this.m.r) * (this.x[1] - this.x[0]); }
    path(pts, axis2) {
      const fy = axis2 ? v => this.sy2(v) : v => this.sy(v);
      let d = '', pen = false;
      for (const [x, y] of pts) {
        if (!isFinite(x) || !isFinite(y)) { pen = false; continue; }
        const X = this.sx(x), Y = Math.max(-1e4, Math.min(1e4, fy(y)));
        d += (pen ? 'L' : 'M') + X.toFixed(1) + ' ' + Y.toFixed(1);
        pen = true;
      }
      return d;
    }
    hit(info) { return info ? ` data-info="${reg(info)}"` : ''; }
    line(pts, o) {
      o = o || {};
      const d = this.path(pts, o.axis2);
      if (!d) return this;
      if (pts.length > 1) this.series.push({ name: o.name || (o.info && o.info.title) || '', pts: pts.filter(p => isFinite(p[0]) && isFinite(p[1])), axis2: !!o.axis2, color: o.color || 'var(--ink)' });
      const st = `stroke:${o.color || 'var(--ink)'};stroke-width:${o.width || 2};${o.dash ? 'stroke-dasharray:' + o.dash + ';' : ''}`;
      this.parts.push(`<path d="${d}" fill="none" style="${st}" class="${o.cls || ''}"/>`);
      if (o.info) this.parts.push(`<path d="${d}" class="hit"${this.hit(o.info)}/>`);
      return this;
    }
    area(pts, o) {
      o = o || {};
      const d = this.path(pts, o.axis2);
      if (!d) return this;
      this.parts.push(`<path d="${d}Z" style="fill:${o.fill};fill-opacity:${o.opacity == null ? 0.25 : o.opacity};stroke:none" class="area"${this.hit(o.info)}/>`);
      return this;
    }
    vline(x, o) { return this.line([[x, this.y[0]], [x, this.y[1]]], o); }
    hline(y, o) { return this.line([[this.x[0], y], [this.x[1], y]], o); }
    point(x, y, o) {
      o = o || {};
      if (!isFinite(x) || !isFinite(y)) return this;
      this.series.push({ name: o.label || (o.info && o.info.title) || 'point', pts: [[x, y]], axis2: !!o.axis2, color: o.color || 'var(--accent)', single: true });
      const X = this.sx(x), Y = o.axis2 ? this.sy2(y) : this.sy(y), r = o.r || 5;
      const shape = o.shape === 'diamond'
        ? `<path d="M${X} ${Y - r - 1}L${X + r + 1} ${Y}L${X} ${Y + r + 1}L${X - r - 1} ${Y}Z"`
        : o.shape === 'square' ? `<rect x="${X - r}" y="${Y - r}" width="${2 * r}" height="${2 * r}"`
          : `<circle cx="${X}" cy="${Y}" r="${r}"`;
      this.over.push(`<g class="pt"${this.hit(o.info)}>${shape} style="fill:${o.color || 'var(--accent)'};stroke:var(--bg);stroke-width:1.5"/>` +
        `<circle cx="${X}" cy="${Y}" r="${r + 7}" class="hitc"/>` +
        (o.label ? `<text x="${X + (o.dx == null ? 8 : o.dx)}" y="${Y + (o.dy == null ? -8 : o.dy)}" class="plabel" text-anchor="${o.anchor || 'start'}">${esc(o.label)}</text>` : '') + '</g>');
      return this;
    }
    text(x, y, s, o) {
      o = o || {};
      if (!isFinite(x) || !isFinite(y)) return this;
      this.over.push(`<text x="${this.sx(x) + (o.dx || 0)}" y="${this.sy(y) + (o.dy || 0)}" class="${o.cls || 'clabel'}" text-anchor="${o.anchor || 'start'}" style="${o.color ? 'fill:' + o.color : ''}"${this.hit(o.info)}>${esc(s)}</text>`);
      return this;
    }
    render() {
      const { w, h, m } = this;
      const X0 = m.l, X1 = w - m.r, Y0 = m.t, Y1 = h - m.b;
      let g = '';
      for (const t of ticks(this.x[0], this.x[1], Math.round((X1 - X0) / 70))) {
        const X = this.sx(t);
        g += `<line x1="${X}" x2="${X}" y1="${Y0}" y2="${Y1}" class="grid"/><text x="${X}" y="${Y1 + 16}" class="tick" text-anchor="middle">${tickLabel(t)}</text>`;
      }
      for (const t of ticks(this.y[0], this.y[1], Math.round((Y1 - Y0) / 45))) {
        const Y = this.sy(t);
        g += `<line x1="${X0}" x2="${X1}" y1="${Y}" y2="${Y}" class="grid"/><text x="${X0 - 6}" y="${Y + 4}" class="tick" text-anchor="end">${tickLabel(t)}</text>`;
      }
      if (this.y2) for (const t of ticks(this.y2[0], this.y2[1], Math.round((Y1 - Y0) / 45))) {
        const Y = this.sy2(t);
        g += `<text x="${X1 + 6}" y="${Y + 4}" class="tick">${tickLabel(t)}</text>`;
      }
      const meta = reg({ plot: { w, h, m, x: this.x, y: this.y, y2: this.y2, xlabel: this.xlabel, ylabel: this.ylabel, y2label: this.y2label, title: this.title, series: this.series } });
      return `<svg viewBox="0 0 ${w} ${h}" class="plot" data-plot="${meta}" preserveAspectRatio="xMidYMid meet">` +
        `<defs><clipPath id="${this.clip}"><rect x="${X0}" y="${Y0}" width="${X1 - X0}" height="${Y1 - Y0}"/></clipPath></defs>` +
        (this.title ? `<text x="${X0}" y="16" class="ptitle">${esc(this.title)}</text>` : '') +
        g +
        `<g clip-path="url(#${this.clip})">${this.parts.join('')}</g>` +
        `<rect x="${X0}" y="${Y0}" width="${X1 - X0}" height="${Y1 - Y0}" class="frame"/>` +
        `<text x="${(X0 + X1) / 2}" y="${h - 8}" class="alabel" text-anchor="middle">${esc(this.xlabel)}</text>` +
        `<text transform="translate(14 ${(Y0 + Y1) / 2}) rotate(-90)" class="alabel" text-anchor="middle">${esc(this.ylabel)}</text>` +
        (this.y2 ? `<text transform="translate(${w - 10} ${(Y0 + Y1) / 2}) rotate(90)" class="alabel" text-anchor="middle">${esc(this.y2label)}</text>` : '') +
        `<g clip-path="url(#${this.clip})">${this.over.join('')}</g></svg>`;
    }
  }

  const api = { Plot, registry, reg, clearRegistry, ticks, esc };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Charts = api;
})(this);
