// Легкий лінійний графік на <canvas> без сторонніх бібліотек.
// Можливості: кілька серій, розриви при відсутності даних, лінії порогів,
// легенда з поточними значеннями, перехрестя з підказкою (мишка і дотик).

const css = (el, name) => getComputedStyle(el).getPropertyValue(name).trim();

function niceStep(span, count) {
  const raw = span / Math.max(count, 1);
  const pow = 10 ** Math.floor(Math.log10(raw));
  const n = raw / pow;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * pow;
}

const pad2 = (n) => String(n).padStart(2, '0');
function timeLabel(t, withSec) {
  const d = new Date(t);
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}` + (withSec ? `:${pad2(d.getSeconds())}` : '');
}

export class LineChart {
  /**
   * @param {HTMLElement} root
   * @param {{series: {key:string,label:string,color:string}[], format:(v:number)=>string,
   *          yMin?:number, yMax?:number, yMinSpan?:number, tickFormat?:(v:number)=>string}} opts
   */
  constructor(root, opts) {
    this.root = root;
    this.opts = opts;
    this.points = [];
    this.thresholds = [];
    this.range = 300_000;
    this.now = Date.now();
    this.hoverX = null;

    root.innerHTML = '';
    this.legend = document.createElement('div');
    this.legend.className = 'chart-legend';
    this.wrap = document.createElement('div');
    this.wrap.className = 'chart-canvas-wrap';
    this.canvas = document.createElement('canvas');
    this.canvas.setAttribute('role', 'img');
    this.tip = document.createElement('div');
    this.tip.className = 'chart-tip';
    this.tip.hidden = true;
    this.empty = document.createElement('div');
    this.empty.className = 'chart-empty';
    this.empty.textContent = 'Немає даних';
    this.wrap.append(this.canvas, this.tip, this.empty);
    root.append(this.legend, this.wrap);

    this.legendVals = {};
    if (opts.series.length > 1) {
      for (const s of opts.series) {
        const item = document.createElement('span');
        item.innerHTML = `<span class="sw" style="background:var(${s.color})"></span>${s.label}<b>—</b>`;
        this.legendVals[s.key] = item.querySelector('b');
        this.legend.append(item);
      }
    } else {
      this.legend.hidden = true;
    }

    const move = (e) => { this.hoverX = e.offsetX; this.draw(); };
    const leave = () => { this.hoverX = null; this.draw(); };
    this.canvas.addEventListener('pointermove', move);
    this.canvas.addEventListener('pointerdown', move);
    this.canvas.addEventListener('pointerleave', leave);
    this.canvas.addEventListener('pointercancel', leave);

    new ResizeObserver(() => this.draw()).observe(this.wrap);
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => this.draw());
  }

  /** points: масив об'єктів {t, [key]: number|null}, відсортований за t */
  setData(points, { range, now, thresholds = [] } = {}) {
    this.points = points;
    if (range) this.range = range;
    this.now = now ?? Date.now();
    this.thresholds = thresholds;
    const last = points[points.length - 1];
    for (const s of this.opts.series) {
      if (this.legendVals[s.key]) {
        const v = last?.[s.key];
        this.legendVals[s.key].textContent = v == null ? '—' : this.opts.format(v);
      }
    }
    this.draw();
  }

  draw() {
    const { canvas, opts } = this;
    const w = this.wrap.clientWidth, h = this.wrap.clientHeight;
    if (!w || !h) return;
    const dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);

    const colors = {
      surface: css(this.root, '--surface-1'),
      text2: css(this.root, '--text-secondary'),
      grid: css(this.root, '--grid'),
      axis: css(this.root, '--axis'),
      warn: css(this.root, '--warning'),
      crit: css(this.root, '--critical'),
    };
    const seriesColor = Object.fromEntries(opts.series.map((s) => [s.key, css(this.root, s.color)]));

    const t1 = this.now, t0 = t1 - this.range;
    const visible = this.points.filter((p) => p.t >= t0 - 10_000);
    const hasData = visible.some((p) => opts.series.some((s) => p[s.key] != null));
    this.empty.hidden = hasData;

    // ---- шкала Y ----
    let lo = Infinity, hi = -Infinity;
    for (const p of visible) for (const s of opts.series) {
      const v = p[s.key];
      if (v != null) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    }
    for (const th of this.thresholds) hi = Math.max(hi, th.value + 2);
    if (!isFinite(lo)) { lo = 0; hi = 1; }
    let yMin = opts.yMin ?? lo, yMax = opts.yMax ?? hi;
    if (opts.yMin == null && opts.yMax == null) { yMin = Math.max(0, lo - (hi - lo) * 0.15); }
    if (opts.yMax == null) yMax = Math.max(hi, yMin + (opts.yMinSpan ?? 1));
    // для байтів крок рахуємо в КБ/МБ, щоб підписи були круглими (50 КБ, а не 48,8 КБ)
    const unit = opts.binary ? 1024 ** Math.max(0, Math.floor(Math.log(Math.max(yMax - yMin, 1)) / Math.log(1024))) : 1;
    const step = niceStep((yMax - yMin) / unit, 4) * unit;
    yMin = Math.floor(yMin / step) * step;
    yMax = Math.ceil(yMax / step) * step;
    if (opts.yMax != null) yMax = opts.yMax;

    const tickFmt = opts.tickFormat ?? ((v) => String(Math.round(v)));
    ctx.font = '11px system-ui, -apple-system, "Segoe UI", sans-serif';
    let labelW = 0;
    for (let v = yMin; v <= yMax + 1e-9; v += step) labelW = Math.max(labelW, ctx.measureText(tickFmt(v)).width);

    const L = Math.ceil(labelW) + 8, R = 8, T = 6, B = 20;
    const pw = w - L - R, ph = h - T - B;
    const x = (t) => L + ((t - t0) / (t1 - t0)) * pw;
    const y = (v) => T + ph - ((v - yMin) / (yMax - yMin || 1)) * ph;

    // ---- сітка та підписи ----
    ctx.lineWidth = 1;
    ctx.fillStyle = colors.text2;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    for (let v = yMin; v <= yMax + 1e-9; v += step) {
      const yy = Math.round(y(v)) + 0.5;
      ctx.strokeStyle = v === yMin ? colors.axis : colors.grid;
      ctx.beginPath(); ctx.moveTo(L, yy); ctx.lineTo(w - R, yy); ctx.stroke();
      ctx.fillText(tickFmt(v), L - 6, yy);
    }
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    const withSec = this.range <= 120_000;
    for (let i = 0; i <= 3; i++) {
      const t = t0 + (i / 3) * (t1 - t0);
      ctx.textAlign = i === 0 ? 'left' : i === 3 ? 'right' : 'center';
      ctx.fillText(timeLabel(t, withSec), x(t), T + ph + 5);
    }

    // ---- пороги ----
    ctx.save();
    ctx.setLineDash([4, 4]);
    for (const th of this.thresholds) {
      if (th.value < yMin || th.value > yMax) continue;
      const yy = Math.round(y(th.value)) + 0.5;
      ctx.strokeStyle = th.level === 'crit' ? colors.crit : colors.warn;
      ctx.beginPath(); ctx.moveTo(L, yy); ctx.lineTo(w - R, yy); ctx.stroke();
    }
    ctx.restore();

    // ---- лінії ----
    ctx.save();
    ctx.beginPath(); ctx.rect(L, T - 4, pw + 4, ph + 8); ctx.clip();
    const gap = Math.max(15_000, (this.range / 300) * 3);
    ctx.lineWidth = 2;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    for (const s of opts.series) {
      ctx.strokeStyle = seriesColor[s.key];
      ctx.beginPath();
      let prev = null;
      for (const p of visible) {
        const v = p[s.key];
        if (v == null) { prev = null; continue; }
        if (prev && p.t - prev.t <= gap) ctx.lineTo(x(p.t), y(v));
        else ctx.moveTo(x(p.t), y(v));
        prev = p;
      }
      ctx.stroke();
    }
    // остання точка кожної серії
    const last = visible[visible.length - 1];
    if (last && this.hoverX == null) {
      for (const s of opts.series) if (last[s.key] != null) this._dot(ctx, x(last.t), y(last[s.key]), seriesColor[s.key], colors.surface);
    }
    ctx.restore();

    // ---- перехрестя та підказка ----
    if (this.hoverX != null && hasData && this.hoverX >= L) {
      const tHover = t0 + ((this.hoverX - L) / pw) * (t1 - t0);
      let best = null;
      for (const p of visible) if (!best || Math.abs(p.t - tHover) < Math.abs(best.t - tHover)) best = p;
      if (best) {
        const xx = Math.round(x(best.t)) + 0.5;
        ctx.strokeStyle = colors.axis;
        ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(xx, T); ctx.lineTo(xx, T + ph); ctx.stroke();
        let rows = '';
        for (const s of opts.series) {
          const v = best[s.key];
          if (v != null) this._dot(ctx, xx, y(v), seriesColor[s.key], colors.surface);
          rows += `<div><span class="sw" style="background:var(${s.color})"></span>${s.label}: <b>${v == null ? '—' : opts.format(v)}</b></div>`;
        }
        this.tip.innerHTML = `<div class="tip-time">${timeLabel(best.t, true)}</div>${rows}`;
        this.tip.hidden = false;
        const tw = this.tip.offsetWidth;
        const left = xx + 10 + tw > w ? Math.max(xx - tw - 10, 0) : xx + 10;
        this.tip.style.left = `${left}px`;
        return;
      }
    }
    this.tip.hidden = true;
  }

  _dot(ctx, cx, cy, color, ring) {
    ctx.beginPath();
    ctx.arc(cx, cy, 4, 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();
    ctx.lineWidth = 2;
    ctx.strokeStyle = ring;
    ctx.stroke();
  }
}
