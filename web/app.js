// PC Monitor — веб-застосунок для телефона.
// Підписується на MQTT-брокер через WebSocket і показує телеметрію ПК.
import { LineChart } from './linechart.js';

const $ = (id) => document.getElementById(id);
const SETTINGS_KEY = 'pcmon.settings';
const SELECTED_KEY = 'pcmon.selectedPc';
const RANGE_KEY = 'pcmon.range';
const KEEP_MS = 30 * 60_000;      // скільки історії тримати в пам'яті
const STALE_MS = 6_000;           // після цього дані вважаються застарілими

const METRIC_META = {
  cpu_temp: { title: 'Температура CPU', unit: '°C', tile: 'cpu', get: (d) => d.cpu?.temp },
  cpu_load: { title: 'Завантаження CPU', unit: '%', tile: 'cpu', get: (d) => d.cpu?.load },
  gpu_temp: { title: 'Температура GPU', unit: '°C', tile: 'gpu', get: (d) => d.gpu?.temp },
  gpu_load: { title: 'Завантаження GPU', unit: '%', tile: 'gpu', get: (d) => d.gpu?.load },
  ram_percent: { title: "Оперативна пам'ять", unit: '%', tile: 'ram', get: (d) => d.ram?.percent },
  disk_percent: { title: 'Заповненість диска', unit: '%', tile: 'disk',
    get: (d) => Math.max(...(d.disks ?? []).map((x) => x.percent)) },
};
const LEVEL_TEXT = { ok: 'Норма', warn: 'Увага', crit: 'Критично' };
const LEVEL_ICON = { ok: '✓', warn: '⚠', crit: '⛔' };

// ---------------------------------------------------------------- форматування
const nf1 = new Intl.NumberFormat('uk-UA', { maximumFractionDigits: 1 });
const nf0 = new Intl.NumberFormat('uk-UA', { maximumFractionDigits: 0 });
const pct = (v) => (v == null ? '—' : `${nf0.format(v)} %`);
const deg = (v) => (v == null ? '—' : `${nf0.format(v)} °C`);
function bytes(v) {
  if (v == null) return '—';
  const u = ['Б', 'КБ', 'МБ', 'ГБ', 'ТБ'];
  let i = 0;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${(i ? nf1 : nf0).format(v)} ${u[i]}`;
}
const speed = (v) => (v == null ? '—' : `${bytes(v)}/с`);
function duration(s) {
  if (s == null) return '—';
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return d ? `${d} д ${h} год` : h ? `${h} год ${m} хв` : `${m} хв`;
}
const clock = (t) => new Date(t).toLocaleTimeString('uk-UA');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

// ---------------------------------------------------------------- налаштування
function defaultUrl() {
  const host = location.hostname || 'localhost';
  return `${location.protocol === 'https:' ? 'wss' : 'ws'}://${host}:9001`;
}
const DEFAULTS = { url: defaultUrl(), username: '', password: '', prefix: 'pcmon', sound: true, vibrate: true, notify: false };

function loadSettings() {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(SETTINGS_KEY) || '{}') }; }
  catch { return { ...DEFAULTS }; }
}
let settings = loadSettings();
const hasSavedSettings = !!localStorage.getItem(SETTINGS_KEY);

// ---------------------------------------------------------------- стан
const state = {
  client: null,
  pcs: new Map(),             // pcId -> {id, info, status, last, lastAt, points[], seq, recv, lost, rtt[], alerts[]}
  current: localStorage.getItem(SELECTED_KEY) || null,
  range: Number(localStorage.getItem(RANGE_KEY)) || 300,
  prefix: 'pcmon',
  clientId: `pcmon-web-${Math.random().toString(16).slice(2, 10)}`,
};

function pc(id) {
  if (!state.pcs.has(id)) {
    state.pcs.set(id, { id, info: null, status: null, last: null, lastAt: 0, points: [], seq: null, recv: 0, lost: 0, rtt: [], alerts: [] });
  }
  return state.pcs.get(id);
}
const pcName = (p) => p.info?.display_name || p.info?.hostname || p.id;

// ---------------------------------------------------------------- MQTT
function connect() {
  if (state.client) { state.client.end(true); state.client = null; }
  if (!window.mqtt) {
    setConn('error', 'Бібліотека mqtt.js не завантажилася (немає інтернету?)');
    return;
  }
  setConn('connecting', 'Підключення…');
  $('dBroker').textContent = settings.url;
  const client = window.mqtt.connect(settings.url, {
    clientId: state.clientId,
    username: settings.username || undefined,
    password: settings.password || undefined,
    reconnectPeriod: 2000,
    connectTimeout: 6000,
    keepalive: 30,
    clean: true,
  });
  state.client = client;
  const prefix = settings.prefix.replace(/\/+$/, '') || 'pcmon';
  state.prefix = prefix;

  client.on('connect', () => {
    setConn('online', 'Підключено до брокера');
    client.subscribe(`${prefix}/+/+`, { qos: 1 });
    renderEmpty();
    setTimeout(fallbackSelection, 3000);
  });
  client.on('reconnect', () => setConn('connecting', 'Перепідключення…'));
  client.on('offline', () => setConn('error', 'Брокер недоступний'));
  client.on('error', (err) => setConn('error', `Помилка: ${err.message}`));
  client.on('message', (topic, payload) => onMessage(prefix, topic, payload));
}

function setConn(kind, text) {
  $('conn').dataset.state = kind;
  $('connText').textContent = text;
  renderEmpty();
}

function onMessage(prefix, topic, payload) {
  const parts = topic.slice(prefix.length + 1).split('/');
  if (parts.length !== 2) return;
  const [id, kind] = parts;
  const text = new TextDecoder().decode(payload);
  const p = pc(id);

  if (kind === 'status') {
    p.status = text;
    renderPcList();
    if (id === state.current) renderStatusLine();
    return;
  }
  let data;
  try { data = JSON.parse(text); } catch { return; }

  if (kind === 'info') {
    p.info = data;
    renderPcList();
    if (id === state.current) render();
  } else if (kind === 'telemetry') {
    onTelemetry(p, data);
  } else if (kind === 'history') {
    mergeHistory(p, data);
    if (id === state.current) renderCharts();
  } else if (kind === 'alert') {
    onAlert(p, data);
  } else if (kind === 'alerts') {
    // збережений агентом журнал (retain) — видно навіть події до відкриття сторінки
    p.alerts = Array.isArray(data.events) ? data.events : [];
    renderAlertLog();
  } else if (kind === 'pong') {
    onPong(p, data);
  }
}

// ---------------------------------------------------------------- затримка «туди-назад»
// Телефон надсилає ping зі своєю міткою часу, агент одразу повертає pong.
// Обидві мітки з одного годинника (performance.now), тому розбіжність
// годинників ПК і телефона на результат не впливає.
const PING_EVERY_MS = 2000;
setInterval(() => {
  const c = state.client;
  if (!c?.connected || !state.current || document.visibilityState !== 'visible') return;
  if (state.pcs.get(state.current)?.status !== 'online') return;
  c.publish(`${state.prefix}/${state.current}/ping`, JSON.stringify({ c: state.clientId, t: performance.now() }));
}, PING_EVERY_MS);

function onPong(p, d) {
  if (d.c !== state.clientId || typeof d.t !== 'number') return; // це відповідь іншому телефону
  p.rtt.push(performance.now() - d.t);
  if (p.rtt.length > 50) p.rtt.shift();
  if (p.id === state.current) renderDiag(p);
}

function toPoint(d) {
  return {
    t: d.ts,
    cpuLoad: d.cpu?.load ?? null, cpuTemp: d.cpu?.temp ?? null,
    gpuLoad: d.gpu?.load ?? null, gpuTemp: d.gpu?.temp ?? null,
    ram: d.ram?.percent ?? null,
    up: d.net?.up ?? null, down: d.net?.down ?? null,
  };
}

function onTelemetry(p, d) {
  // статистика доставки
  if (p.seq != null && d.seq > p.seq + 1) p.lost += d.seq - p.seq - 1;
  if (p.seq != null && d.seq < p.seq) p.lost = 0; // агент перезапустився
  p.seq = d.seq;
  p.recv++;

  p.last = d;
  p.lastAt = Date.now();
  if (p.status !== 'online') p.status = 'online';
  p.points.push(toPoint(d));
  const cutoff = Date.now() - KEEP_MS;
  while (p.points.length && p.points[0].t < cutoff) p.points.shift();

  if (!state.current) selectPc(p.id);
  if (!document.getElementById('pcSelect').querySelector(`option[value="${CSS.escape(p.id)}"]`)) renderPcList();
  if (p.id === state.current) render();
}

function mergeHistory(p, h) {
  if (!Array.isArray(h.points) || !h.fields) return;
  const idx = Object.fromEntries(h.fields.map((f, i) => [f, i]));
  const firstLive = p.points[0]?.t ?? Infinity;
  const older = h.points
    .filter((r) => r[idx.t] < firstLive - 1000)
    .map((r) => ({
      t: r[idx.t], cpuLoad: r[idx.cpu_load], cpuTemp: r[idx.cpu_temp],
      gpuLoad: r[idx.gpu_load], gpuTemp: r[idx.gpu_temp], ram: r[idx.ram],
      up: r[idx.net_up], down: r[idx.net_down],
    }));
  if (older.length) p.points = older.concat(p.points);
}

function onAlert(p, ev) {
  if (!p.alerts.some((a) => a.ts === ev.ts && a.metric === ev.metric)) p.alerts.push(ev);
  renderAlertLog();
  if (ev.level !== 'ok') notify(ev, p);
}

// ---------------------------------------------------------------- сигнали
let audioCtx = null;
function unlockAudio() {
  if (!audioCtx) {
    try { audioCtx = new (window.AudioContext || window.webkitAudioContext)(); } catch { return; }
  }
  if (audioCtx.state === 'suspended') audioCtx.resume();
}
document.addEventListener('pointerdown', unlockAudio, { passive: true });

function beep(level) {
  if (!audioCtx) return;
  const count = level === 'crit' ? 3 : 1;
  const freq = level === 'crit' ? 880 : 660;
  for (let i = 0; i < count; i++) {
    const t = audioCtx.currentTime + i * 0.3;
    const osc = audioCtx.createOscillator(), gain = audioCtx.createGain();
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(0.0001, t);
    gain.gain.exponentialRampToValueAtTime(0.25, t + 0.02);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.2);
    osc.connect(gain).connect(audioCtx.destination);
    osc.start(t); osc.stop(t + 0.22);
  }
}

function notify(ev, p) {
  if (settings.sound) beep(ev.level);
  if (settings.vibrate && navigator.vibrate) navigator.vibrate(ev.level === 'crit' ? [300, 120, 300, 120, 300] : [200]);
  if (settings.notify && window.Notification?.permission === 'granted') {
    try { new Notification(`PC Monitor — ${pcName(p)}`, { body: ev.message, tag: `${p.id}-${ev.metric}` }); } catch { /* ignore */ }
  }
}

// ---------------------------------------------------------------- рендер
const charts = {
  load: new LineChart($('chartLoad'), {
    series: [{ key: 'cpuLoad', label: 'CPU', color: '--series-1' }, { key: 'gpuLoad', label: 'GPU', color: '--series-2' }],
    yMin: 0, yMax: 100, format: pct,
  }),
  temp: new LineChart($('chartTemp'), {
    series: [{ key: 'cpuTemp', label: 'CPU', color: '--series-1' }, { key: 'gpuTemp', label: 'GPU', color: '--series-2' }],
    yMinSpan: 20, format: deg,
  }),
  ram: new LineChart($('chartRam'), {
    series: [{ key: 'ram', label: "Пам'ять", color: '--series-3' }],
    yMin: 0, yMax: 100, format: pct,
  }),
  net: new LineChart($('chartNet'), {
    series: [{ key: 'down', label: 'Отримано', color: '--series-4' }, { key: 'up', label: 'Відправлено', color: '--series-5' }],
    yMin: 0, yMinSpan: 1024, binary: true, format: speed,
    tickFormat: (v) => bytes(v).replace(' ', ' '),
  }),
};

function selectPc(id) {
  state.current = id;
  localStorage.setItem(SELECTED_KEY, id);
  renderPcList();
  render();
}

function renderPcList() {
  const sel = $('pcSelect');
  const ids = [...state.pcs.keys()].sort();
  sel.innerHTML = ids.length
    ? ids.map((id) => {
        const p = state.pcs.get(id);
        const mark = p.status === 'online' ? '●' : '○';
        return `<option value="${esc(id)}">${mark} ${esc(pcName(p))}</option>`;
      }).join('')
    : '<option value="">Немає ПК</option>';
  if (state.current && state.pcs.has(state.current)) sel.value = state.current;
}

// Якщо збережений ПК так і не з'явився (або офлайн), через кілька секунд
// після підключення перемикаємося на перший ПК, що онлайн.
function fallbackSelection() {
  const cur = state.current && state.pcs.get(state.current);
  if (cur && cur.status !== 'offline') return;
  const online = [...state.pcs.keys()].sort().find((id) => state.pcs.get(id).status === 'online');
  if (online && online !== state.current) selectPc(online);
}

function renderEmpty() {
  const p = state.current && state.pcs.get(state.current);
  const show = !p || !p.last;
  $('emptyState').hidden = !show;
  $('dashboard').hidden = show;
  if (!show) return;
  const conn = $('conn').dataset.state;
  $('emptyText').innerHTML = conn !== 'online'
    ? `Немає зв'язку з брокером <b>${esc(settings.url)}</b>.<br>Перевірте, що Mosquitto запущено і телефон у тій самій Wi-Fi мережі, або змініть адресу в налаштуваннях.`
    : state.pcs.size
      ? 'Комп\'ютер зареєстровано, але дані ще не надходили. Чи запущено агент?'
      : 'Підключено до брокера. Запустіть агент на ПК: <code>py agent.py</code>';
}

function renderStatusLine() {
  const p = state.pcs.get(state.current);
  if (!p) { $('pcState').textContent = ''; return; }
  const stale = p.lastAt && Date.now() - p.lastAt > STALE_MS;
  let text;
  if (p.status === 'offline') text = 'ПК офлайн';
  else if (stale) text = `немає даних ${Math.round((Date.now() - p.lastAt) / 1000)} с`;
  else text = p.last ? `оновлено ${clock(p.lastAt)}` : '';
  if (p.info) text = `${pcName(p)} · ${text}`;
  $('pcState').textContent = text;
  $('dashboard').classList.toggle('stale', !!(p.status === 'offline' || stale));
}

function setMeter(id, v) { $(id).style.width = `${Math.max(0, Math.min(100, v ?? 0))}%`; }

function render() {
  renderEmpty();
  renderStatusLine();
  const p = state.pcs.get(state.current);
  if (!p?.last) return;
  const d = p.last;

  // CPU
  $('cpuLoad').textContent = pct(d.cpu.load);
  $('cpuTemp').textContent = deg(d.cpu.temp);
  setMeter('cpuMeter', d.cpu.load);
  $('cpuFreq').textContent = d.cpu.freq ? `${nf0.format(d.cpu.freq)} МГц` : '—';
  $('cpuPower').textContent = d.cpu.power != null ? `${nf1.format(d.cpu.power)} Вт` : '—';
  $('cpuTempHint').hidden = d.cpu.temp != null;
  const cores = d.cpu.cores ?? [];
  const coresEl = $('cpuCores');
  if (coresEl.children.length !== cores.length) coresEl.innerHTML = cores.map(() => '<span></span>').join('');
  cores.forEach((c, i) => {
    coresEl.children[i].style.height = `${Math.max(c, 2)}%`;
    coresEl.children[i].title = `Ядро ${i + 1}: ${pct(c)}`;
  });

  // GPU
  const g = d.gpu;
  $('gpuLoad').textContent = pct(g?.load);
  $('gpuTemp').textContent = deg(g?.temp);
  setMeter('gpuMeter', g?.load);
  $('gpuMem').textContent = g?.mem_used != null && g?.mem_total
    ? `${bytes(g.mem_used * 2 ** 20)} / ${bytes(g.mem_total * 2 ** 20)}` : '—';
  $('gpuPower').textContent = g?.power != null ? `${nf1.format(g.power)} Вт` : '—';
  $('gpuName').textContent = g?.name || 'Дані про відеокарту недоступні';

  // RAM
  $('ramPct').textContent = pct(d.ram.percent);
  setMeter('ramMeter', d.ram.percent);
  $('ramUsed').textContent = bytes(d.ram.used);
  $('ramTotal').textContent = bytes(d.ram.total);

  // мережа
  $('netDown').textContent = speed(d.net.down);
  $('netUp').textContent = speed(d.net.up);
  $('uptime').textContent = duration(d.uptime);

  // диски
  $('disks').innerHTML = (d.disks ?? []).map((x) => `
    <div class="disk-row">
      <div class="disk-head"><span>${esc(x.mount)}</span><span>${bytes(x.used)} / ${bytes(x.total)} · ${pct(x.percent)}</span></div>
      <div class="meter"><span style="width:${x.percent}%"></span></div>
    </div>`).join('');

  renderAlerts(p);
  renderCharts();
  renderDiag(p);
}

function renderAlerts(p) {
  const active = p.last.alerts ?? {};
  // фішки на плитках
  const tileLevel = {};
  for (const [metric, level] of Object.entries(active)) {
    const tile = METRIC_META[metric]?.tile;
    if (tile && (tileLevel[tile] !== 'crit')) tileLevel[tile] = level;
  }
  document.querySelectorAll('.chip[data-for]').forEach((chip) => {
    const lvl = tileLevel[chip.dataset.for];
    chip.dataset.level = lvl || '';
    chip.textContent = lvl ? `${LEVEL_ICON[lvl]} ${LEVEL_TEXT[lvl]}` : '';
  });
  // банер
  const items = Object.entries(active)
    .sort(([, a], [, b]) => (a === 'crit' ? -1 : 0) - (b === 'crit' ? -1 : 0))
    .map(([metric, level]) => {
      const m = METRIC_META[metric] ?? { title: metric, unit: '', get: () => null };
      const v = m.get(p.last);
      return `<div class="alert-item" data-level="${level}"><span class="alert-icon">${LEVEL_ICON[level]}</span>
        <span>${LEVEL_TEXT[level]}: ${esc(m.title)} — ${v == null || !isFinite(v) ? '—' : nf0.format(v) + ' ' + m.unit}</span></div>`;
    });
  $('alertBanner').innerHTML = items.join('');
  $('alertBanner').hidden = !items.length;
}

function renderCharts() {
  const p = state.pcs.get(state.current);
  if (!p) return;
  const range = state.range * 1000;
  const now = Date.now();
  const th = p.info?.thresholds ?? {};
  const tempTh = [];
  for (const key of ['cpu_temp', 'gpu_temp']) {
    const t = th[key];
    if (!t || t.enabled === false) continue;
    for (const level of ['warn', 'crit']) {
      if (t[level] != null && !tempTh.some((x) => x.value === t[level])) tempTh.push({ value: t[level], level });
    }
  }
  charts.load.setData(p.points, { range, now });
  charts.temp.setData(p.points, { range, now, thresholds: tempTh });
  charts.ram.setData(p.points, { range, now });
  charts.net.setData(p.points, { range, now });
}

function renderDiag(p) {
  const r = [...p.rtt].sort((a, b) => a - b);
  if (r.length) {
    const med = r[Math.floor(r.length / 2)];
    $('dRtt').textContent = `${nf0.format(med)} мс (мін ${nf0.format(r[0])}, макс ${nf0.format(r[r.length - 1])})`;
    $('dOneWay').textContent = `≈ ${nf0.format(med / 2)} мс`;
    $('dRttCount').textContent = nf0.format(r.length);
  } else {
    $('dRtt').textContent = $('dOneWay').textContent = '—';
    $('dRttCount').textContent = '0';
  }
  $('dRecv').textContent = nf0.format(p.recv);
  const total = p.recv + p.lost;
  $('dLost').textContent = `${nf0.format(p.lost)} (${nf1.format(total ? (p.lost / total) * 100 : 0)} %)`;
  const src = p.info?.sources;
  $('dAgent').textContent = p.info
    ? `v${p.info.agent_version}, ${p.info.os}; джерела: ${['psutil', 'lhm', 'nvml'].filter((k) => src?.[k]).join(', ')}`
    : '—';
}

function eventTime(t) {
  const d = new Date(t);
  const today = new Date().toDateString() === d.toDateString();
  return today ? clock(t) : `${d.toLocaleDateString('uk-UA', { day: '2-digit', month: '2-digit' })} ${clock(t)}`;
}

function renderAlertLog() {
  const all = [];
  for (const p of state.pcs.values()) for (const a of p.alerts) all.push({ ...a, pc: pcName(p) });
  all.sort((a, b) => b.ts - a.ts);
  const multi = state.pcs.size > 1;
  $('alertLog').innerHTML = all.length
    ? all.slice(0, 50).map((a) => `
    <li><time>${eventTime(a.ts)}</time>
      <span class="lvl">${LEVEL_ICON[a.level] ?? ''} ${LEVEL_TEXT[a.level] ?? ''}</span>
      <span>${multi ? `<b>${esc(a.pc)}</b>: ` : ''}${esc(a.message)}</span></li>`).join('')
    : '<li class="muted">Попереджень ще не було.</li>';
}

// ---------------------------------------------------------------- інтерфейс
$('pcSelect').addEventListener('change', (e) => e.target.value && selectPc(e.target.value));

function renderRange() {
  document.querySelectorAll('#rangeSel button').forEach((b) => b.setAttribute('aria-checked', String(Number(b.dataset.range) === state.range)));
}
document.querySelectorAll('#rangeSel button').forEach((b) => b.addEventListener('click', () => {
  state.range = Number(b.dataset.range);
  localStorage.setItem(RANGE_KEY, String(state.range));
  renderRange();
  renderCharts();
}));
renderRange();

const dlg = $('settings');
const form = $('settingsForm');
const notifySupported = 'Notification' in window && window.isSecureContext;
$('notifyRow').hidden = !notifySupported;

$('settingsBtn').addEventListener('click', () => {
  for (const [k, v] of Object.entries(settings)) {
    const input = form.elements[k];
    if (!input) continue;
    if (input.type === 'checkbox') input.checked = !!v; else input.value = v;
  }
  dlg.returnValue = ''; // інакше закриття через Esc повторить попереднє «Зберегти»
  dlg.showModal();
});
$('testSound').addEventListener('click', () => { unlockAudio(); beep('crit'); navigator.vibrate?.(200); });
dlg.addEventListener('close', async () => {
  if (dlg.returnValue !== 'save') return;
  const f = form.elements;
  settings = {
    url: f.url.value.trim() || DEFAULTS.url,
    username: f.username.value.trim(),
    password: f.password.value,
    prefix: f.prefix.value.trim() || 'pcmon',
    sound: f.sound.checked,
    vibrate: f.vibrate.checked,
    notify: notifySupported && f.notify.checked,
  };
  if (settings.notify && Notification.permission === 'default') await Notification.requestPermission();
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  state.pcs.clear();
  renderPcList();
  connect();
});

// оновлення «застарілості» навіть без нових даних
setInterval(() => {
  renderStatusLine();
  const p = state.pcs.get(state.current);
  if (p && Date.now() - p.lastAt > 2000) renderCharts();
}, 1000);

// ---------------------------------------------------------------- старт
function loadScript(src) {
  return new Promise((resolve) => {
    const s = document.createElement('script');
    s.src = src;
    s.onload = () => resolve(true);
    s.onerror = () => { s.remove(); resolve(false); };
    document.head.append(s);
  });
}
async function ensureMqtt() {
  // локальна копія потрібна, якщо телефон у мережі без інтернету (див. web/vendor)
  for (const src of ['vendor/mqtt.min.js', 'https://unpkg.com/mqtt@5/dist/mqtt.min.js']) {
    if (window.mqtt) return;
    await loadScript(src);
  }
}

async function boot() {
  await ensureMqtt();
  // якщо сторінку віддав агент — беремо з нього адресу брокера та ID ПК
  if (location.protocol.startsWith('http')) {
    try {
      const r = await fetch('agent-config.json', { cache: 'no-store' });
      if (r.ok) {
        const ac = await r.json();
        if (!hasSavedSettings) {
          if (ac.broker_ws_url) settings.url = ac.broker_ws_url;
          else if (ac.broker_ws_port) settings.url = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.hostname}:${ac.broker_ws_port}`;
          if (ac.topic_prefix) settings.prefix = ac.topic_prefix;
        }
        if (!state.current && ac.pc_id) state.current = ac.pc_id;
      }
    } catch { /* сторінку роздає не агент — це нормально */ }
  }
  renderPcList();
  connect();
  if ('serviceWorker' in navigator && window.isSecureContext) {
    navigator.serviceWorker.register('sw.js').catch(() => {});
  }
}
boot();
