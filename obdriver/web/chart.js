// Streifendiagramm: ein Band pro Messwert, gemeinsame Zeitachse, Marker, Fadenkreuz, Zoom/Pan.
// Datenpunkte: [t, mittel, min, max] (Sekunden, Unix-Zeit).
(function () {
  const PALETTE = ["#4ea1ff", "#3ccf91", "#ffb547", "#ff6b8b", "#b48cff", "#4fd1d9", "#e0e36b", "#ff8f4d",
    "#9ad0ff", "#a5e8c7", "#ffd59a", "#ffb0c0"];
  const STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400];

  function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  function fmt(v) {
    if (v == null || isNaN(v)) return "–";
    const a = Math.abs(v);
    return a >= 100 ? v.toFixed(0) : a >= 10 ? v.toFixed(1) : v.toFixed(2);
  }
  function clock(t, withSec) {
    const d = new Date(t * 1000);
    const p = (n) => String(n).padStart(2, "0");
    return p(d.getHours()) + ":" + p(d.getMinutes()) + (withSec ? ":" + p(d.getSeconds()) : "");
  }

  function rel(t) {
    const s = Math.max(0, Math.round(t));
    return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  }

  class StripChart {
    constructor(canvas, opts = {}) {
      this.c = canvas;
      this.ctx = canvas.getContext("2d");
      this.opts = opts;
      this.series = [];
      this.markers = [];
      this.view = null; // [t0, t1]
      this.followSec = opts.follow || 0;
      this.mouse = null;
      this.drag = null;
      this._raf = 0;
      this._bind();
      new ResizeObserver(() => this.draw()).observe(canvas);
    }
    setSeries(s) {
      this.series = s.map((x, i) => Object.assign({ color: PALETTE[i % PALETTE.length] }, x));
      this.draw();
    }
    setMarkers(m) { this.markers = m || []; this.draw(); }
    follow(sec) { this.followSec = sec; this.view = null; this.draw(); }
    setView(t0, t1) { this.view = [t0, t1]; this.followSec = 0; this.draw(); }
    extent() {
      let a = Infinity, b = -Infinity;
      for (const s of this.series) if (s.data.length) { a = Math.min(a, s.data[0][0]); b = Math.max(b, s.data[s.data.length - 1][0]); }
      return a === Infinity ? null : [a, b];
    }
    currentView() {
      if (this.followSec) { const now = Date.now() / 1000; return [now - this.followSec, now]; }
      if (this.view) return this.view;
      let a = Infinity, b = -Infinity;
      for (const s of this.series) for (const d of [s.data, s.data2 || []]) if (d.length) { a = Math.min(a, d[0][0]); b = Math.max(b, d[d.length - 1][0]); }
      if (a !== Infinity && this.series.some((s) => s.data2)) { const pad = Math.max(1, (b - a) * 0.01); return [a - pad, b + pad]; }
      if (this.view) return this.view;
      const e = this.extent();
      if (!e) return [Date.now() / 1000 - 60, Date.now() / 1000];
      const pad = Math.max(1, (e[1] - e[0]) * 0.01);
      return [e[0] - pad, e[1] + pad];
    }
    draw() {
      if (this._raf) return;
      this._raf = requestAnimationFrame(() => { this._raf = 0; this._draw(); });
    }
    _bind() {
      const c = this.c;
      c.addEventListener("mousemove", (e) => {
        const r = c.getBoundingClientRect();
        this.mouse = { x: e.clientX - r.left, y: e.clientY - r.top };
        if (this.drag) {
          const [t0, t1] = this.drag.view;
          const dt = (this.drag.x - this.mouse.x) / this.plotW * (t1 - t0);
          this.view = [t0 + dt, t1 + dt];
          this.followSec = 0;
          this._changed();
        }
        this.draw();
      });
      c.addEventListener("mouseleave", () => { this.mouse = null; this.drag = null; this.draw(); });
      c.addEventListener("mousedown", (e) => {
        const r = c.getBoundingClientRect();
        this.drag = { x: e.clientX - r.left, view: this.currentView() };
      });
      window.addEventListener("mouseup", () => { this.drag = null; });
      c.addEventListener("wheel", (e) => {
        e.preventDefault();
        const r = c.getBoundingClientRect();
        const [t0, t1] = this.currentView();
        const f = e.deltaY > 0 ? 1.25 : 0.8;
        const x = Math.max(0, Math.min(1, (e.clientX - r.left - this.padL) / this.plotW));
        const tm = t0 + x * (t1 - t0);
        const span = Math.max(2, (t1 - t0) * f);
        this.view = [tm - x * span, tm + (1 - x) * span];
        this.followSec = 0;
        this._changed();
        this.draw();
      }, { passive: false });
      c.addEventListener("dblclick", () => {
        this.view = null;
        if (this.opts.onReset) this.opts.onReset();
        this._changed();
        this.draw();
      });
    }
    _changed() {
      clearTimeout(this._rt);
      this._rt = setTimeout(() => this.opts.onRange && this.opts.onRange(this.currentView()), 250);
    }
    _draw() {
      const c = this.c, ctx = this.ctx, dpr = window.devicePixelRatio || 1;
      const W = c.clientWidth, H = c.clientHeight;
      if (!W || !H) return;
      if (c.width !== W * dpr || c.height !== H * dpr) { c.width = W * dpr; c.height = H * dpr; }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);
      const text = css("--text"), muted = css("--muted"), line = css("--line"), warn = css("--warn");
      ctx.font = "12px system-ui, sans-serif";
      const padL = 8, padR = 56, axisH = 22;
      this.padL = padL;
      this.plotW = W - padL - padR;
      const [t0, t1] = this.currentView();
      const X = (t) => padL + (t - t0) / (t1 - t0) * this.plotW;
      const n = this.series.length;
      if (!n) {
        ctx.fillStyle = muted;
        ctx.fillText(this.opts.empty || "Keine Daten", padL + 10, 24);
        return;
      }
      const laneH = (H - axisH) / n;
      const tc = this.mouse && this.mouse.x > padL && this.mouse.x < padL + this.plotW
        ? t0 + (this.mouse.x - padL) / this.plotW * (t1 - t0) : null;

      this.series.forEach((s, i) => {
        const y0 = i * laneH, y1 = y0 + laneH;
        const inView = (p) => p[0] >= t0 - (t1 - t0) * 0.05 && p[0] <= t1 + (t1 - t0) * 0.05;
        const vis = s.data.filter(inView);
        const vis2 = (s.data2 || []).filter(inView);
        let lo = Infinity, hi = -Infinity;
        for (const p of vis.concat(vis2)) { if (p[2] != null) lo = Math.min(lo, p[2]); if (p[3] != null) hi = Math.max(hi, p[3]); }
        if (lo === Infinity) { lo = 0; hi = 1; }
        if (hi - lo < 1e-9) { lo -= 1; hi += 1; }
        const pad = (hi - lo) * 0.12;
        lo -= pad; hi += pad;
        const top = y0 + 18, bot = y1 - 4;
        const Y = (v) => bot - (v - lo) / (hi - lo) * (bot - top);
        ctx.strokeStyle = line;
        ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(0, y1 + 0.5); ctx.lineTo(W, y1 + 0.5); ctx.stroke();
        if (s.range) { // Richtwert-Band
          ctx.fillStyle = "rgba(60,207,145,0.07)";
          const ya = Y(s.range[1]), yb = Y(s.range[0]);
          ctx.fillRect(padL, Math.max(top, ya), this.plotW, Math.min(bot, yb) - Math.max(top, ya));
        }
        ctx.save();
        ctx.beginPath(); ctx.rect(padL, y0, this.plotW, laneH); ctx.clip();
        // min/max-Band
        if (vis.some((p) => p[2] !== p[3])) {
          ctx.fillStyle = s.color + "33";
          ctx.beginPath();
          vis.forEach((p, k) => { const x = X(p[0]), y = Y(p[3]); k ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
          for (let k = vis.length - 1; k >= 0; k--) ctx.lineTo(X(vis[k][0]), Y(vis[k][2]));
          ctx.closePath(); ctx.fill();
        }
        ctx.strokeStyle = s.color;
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        let prevT = null;
        const gap = s.gap || 10;
        vis.forEach((p) => {
          const x = X(p[0]), y = Y(p[1]);
          if (prevT === null || p[0] - prevT > gap) ctx.moveTo(x, y); else ctx.lineTo(x, y);
          prevT = p[0];
        });
        ctx.stroke();
        if (vis2.length) { // Vergleichskurve (gestrichelt)
          ctx.strokeStyle = s.color2 || "#ff6b8b";
          ctx.setLineDash([5, 3]);
          ctx.beginPath();
          let pt = null;
          vis2.forEach((p) => { const x = X(p[0]), y = Y(p[1]); if (pt === null || p[0] - pt > gap) ctx.moveTo(x, y); else ctx.lineTo(x, y); pt = p[0]; });
          ctx.stroke();
          ctx.setLineDash([]);
        }
        ctx.restore();
        // Beschriftung
        let cur = vis.length ? vis[vis.length - 1] : null;
        if (tc != null && vis.length) {
          cur = vis.reduce((a, b) => Math.abs(b[0] - tc) < Math.abs(a[0] - tc) ? b : a);
        }
        ctx.fillStyle = s.color;
        ctx.fillText(s.name, padL + 6, y0 + 13);
        const nameW = ctx.measureText(s.name).width;
        ctx.fillStyle = text;
        if (cur) ctx.fillText(`${fmt(cur[1])} ${s.unit || ""}`, padL + 14 + nameW, y0 + 13);
        if (vis2.length) {
          const c2 = tc != null ? vis2.reduce((a, b) => Math.abs(b[0] - tc) < Math.abs(a[0] - tc) ? b : a) : vis2[vis2.length - 1];
          const off = padL + 14 + nameW + ctx.measureText(`${fmt(cur ? cur[1] : null)} ${s.unit || ""}`).width + 14;
          ctx.fillStyle = s.color2 || "#ff6b8b";
          ctx.fillText(`B: ${fmt(c2[1])}`, off, y0 + 13);
        }
        ctx.fillStyle = muted;
        ctx.fillText(fmt(hi - pad), padL + this.plotW + 6, top + 4);
        ctx.fillText(fmt(lo + pad), padL + this.plotW + 6, bot);
      });

      // Zeitachse
      const span = t1 - t0;
      const step = STEPS.find((s) => this.plotW / (span / s) >= 90) || 28800;
      ctx.fillStyle = muted;
      ctx.strokeStyle = line;
      for (let t = Math.ceil(t0 / step) * step; t <= t1; t += step) {
        const x = X(t);
        ctx.beginPath(); ctx.moveTo(x + 0.5, 0); ctx.lineTo(x + 0.5, H - axisH); ctx.globalAlpha = 0.35; ctx.stroke(); ctx.globalAlpha = 1;
        ctx.fillText(this.opts.relative ? rel(t) : clock(t, step < 60), x - 22, H - 6);
      }
      // Marker
      for (const m of this.markers) {
        if (m.t < t0 || m.t > t1) continue;
        const x = X(m.t);
        ctx.strokeStyle = warn; ctx.setLineDash([4, 3]); ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H - axisH); ctx.stroke(); ctx.setLineDash([]);
        ctx.fillStyle = warn;
        ctx.fillText("⚑ " + (m.label || ""), x + 4, H - axisH - 6);
      }
      // Fadenkreuz
      if (tc != null) {
        const x = X(tc);
        ctx.strokeStyle = text; ctx.globalAlpha = 0.5; ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(x + 0.5, 0); ctx.lineTo(x + 0.5, H - axisH); ctx.stroke(); ctx.globalAlpha = 1;
        ctx.fillStyle = text;
        ctx.fillText(this.opts.relative ? rel(tc) : clock(tc, true), Math.min(x + 4, W - 70), H - axisH - 20);
      }
    }
  }
  window.StripChart = StripChart;
  window.CHART_PALETTE = PALETTE;
})();
