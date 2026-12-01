const $ = s => document.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const nice = c => esc(c.replace(/[_-]/g, ' ').replace(/^./, m => m.toUpperCase()));
let S = null, page = '', shownSeq = null, view = null, soundOn = true;
const PAGES = {};

async function api(url, opt = {}) {
  if (opt.json !== undefined) { opt.body = JSON.stringify(opt.json); opt.headers = {'Content-Type': 'application/json'}; opt.method ||= 'POST'; }
  const r = await fetch(url, opt);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Request failed');
  return d;
}
function toast(m) { const t = $('#toast'); t.textContent = m; t.style.display = 'block'; clearTimeout(t.h); t.h = setTimeout(() => t.style.display = 'none', 4000); }
const guard = fn => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message); } };
const color = c => S?.classes[c] || '#fff';

function beep(v) {
  if (!soundOn || v === 'PASS') return;
  try {
    const a = beep.a ||= new AudioContext();
    for (let i = 0; i < (v === 'REJECT' ? 3 : 1); i++) {
      const o = a.createOscillator(), g = a.createGain(); o.frequency.value = v === 'REJECT' ? 880 : 520; g.gain.value = .12;
      o.connect(g).connect(a.destination); o.start(a.currentTime + i * .22); o.stop(a.currentTime + i * .22 + .14);
    }
  } catch {}
}

/* ---------- Inspect ---------- */
PAGES.inspect = {
  title: 'Inspection',
  mount(el) {
    shownSeq = null; view = null; this.advice = null;
    el.innerHTML = `<div class="inspect">
    <section class="stage">
      <div class="toolbar">
        <button class="primary" id="go">Inspect part <kbd>Space</kbd></button>
        <button id="auto"></button><button class="quiet" id="live">Live view <kbd>L</kbd></button>
        <label class="btn quiet">Open image<input id="file" type="file" accept="image/*" hidden></label>
        <span class="grow"></span>
        <input id="batch" placeholder="Batch / heat no." aria-label="Batch or heat number">
        <input id="op" placeholder="Operator" aria-label="Operator">
        <button class="quiet" id="snd">Sound on</button>
      </div>
      <div id="alerts"></div>
      <div class="screen" id="screen"></div>
    </section>
    <aside class="side"><div id="result"></div></aside>
    <div class="shift"><div class="tally" id="kpis"></div><div class="film" id="film"></div></div></div>`;
    $('#go').onclick = guard(async () => { await api('/api/inspect', {method: 'POST'}); view = null; await poll(); });
    $('#auto').onclick = guard(async () => { await api('/api/mode', {json: {auto: !S.auto}}); await poll(); });
    $('#live').onclick = () => { view = 'live'; this.screen(null); };
    $('#file').onchange = guard(async e => { const f = new FormData(); f.append('file', e.target.files[0]); e.target.value = ''; await api('/api/inspect/upload', {method: 'POST', body: f}); view = null; await poll(); });
    $('#batch').value = S.batch; $('#op').value = S.operator;
    $('#batch').onchange = e => api('/api/mode', {json: {batch: e.target.value}});
    $('#op').onchange = e => api('/api/mode', {json: {operator: e.target.value}});
    $('#snd').onclick = e => { soundOn = !soundOn; e.target.textContent = soundOn ? 'Sound on' : 'Sound off'; };
    this.screen(null); this.result(null); this.update(true);
  },
  screen(r) {
    const el = $('#screen'); if (!el) return;
    if (!r) {
      el.innerHTML = S.camera === 'none' ? '<div class="msg">No camera signal.<br>Connect a camera, add images to data/replay, or use “Inspect image file”.</div>' : '<img src="/api/stream" alt="Live camera">';
      el.dataset.mode = S.camera === 'none' ? 'none' : 'live'; return;
    }
    el.dataset.mode = 'result'; el.innerHTML = '<canvas></canvas>';
    const c = el.firstChild, img = new Image();
    img.onload = () => {
      c.width = img.width; c.height = img.height; const x = c.getContext('2d'); x.drawImage(img, 0, 0);
      const u = Math.max(img.width, img.height) / 600;
      x.lineWidth = Math.max(1, 2 * u); x.font = `600 ${Math.max(7, 12 * u)}px system-ui`;
      r.defects.forEach((d, i) => {
        const [a, b, e, f] = d.box; x.strokeStyle = color(d.cls); x.strokeRect(a, b, e - a, f - b);
        const t = `${i + 1}`, w = x.measureText(t).width + 8 * u, h = 15 * u;
        x.fillStyle = color(d.cls); x.fillRect(a, Math.max(0, b - h), w, h); x.fillStyle = '#000'; x.fillText(t, a + 4 * u, Math.max(0, b - h) + 12 * u);
      });
    };
    img.src = '/media/inspections/' + encodeURIComponent(r.image);
  },
  result(r) {
    this.current = r;
    const el = $('#result'); if (!el) return;
    if (!r) { el.innerHTML = `<div class="verdict"><strong>Ready</strong><p>Place a part under the camera.</p></div><div class="findings"><section><p class="muted">Press Space to inspect, or start auto mode. The result and defect details appear here.</p></section></div>`; return; }
    const v = r.final || r.verdict;
    el.innerHTML = `<div class="verdict v-${v}" aria-live="assertive"><strong>${v === 'REVIEW' ? 'HOLD' : v}</strong><p>${esc(r.action || ({PASS:'Release part to the next station.',REWORK:'Move to the rework bay.',REJECT:'Quarantine in the reject bin.',REVIEW:'Check the part, then choose a decision.'})[v])}</p>
    <p class="meta">Part ${r.id}, severity ${esc(String(r.severity).toLowerCase())}${r.latency_ms ? `, ${Math.round(r.latency_ms)} ms` : ''}${r.final && r.final !== r.verdict ? `. Operator changed system result ${r.verdict}.` : ''}</p></div>
    <div class="findings"><section><h3>${r.defects.length ? (r.defects.length === 1 ? '1 defect' : r.defects.length + ' defects') : 'No defects detected'}</h3>
    ${r.defects.map((d, i) => `<div class="defect"><b><span class="dot" style="background:${color(d.cls)}"></span>${i + 1}. ${nice(d.cls)}</b><span>${d.severity}</span><span class="small muted">${d.area_pct}% of image, ${Math.round(d.conf * 100)}% confidence${d.size_mm ? `, ${d.size_mm.join(' × ')} mm` : ''}</span></div>`).join('')}</section>
    ${r.defects.length ? '<section><div class="row"><h3 class="grow">Guidance from your SOPs</h3><button id="advise">Ask Llama</button></div><div id="advice"></div></section>' : ''}</div>
    <div class="dock"><div class="decide">${[['PASS','Pass','P'],['REWORK','Rework','W'],['REJECT','Reject','X']].map(([k,n,key]) => `<button class="${k} ${r.final === k ? 'chosen' : ''}" data-d="${k}">${n}<kbd>${key}</kbd></button>`).join('')}</div>
    <input id="note" maxlength="500" placeholder="Note, saved when you choose a decision" aria-label="Operator note" value="${esc(r.note || '')}"></div>`;
    el.querySelectorAll('[data-d]').forEach(b => b.onclick = () => this.decide(b.dataset.d));
    const a = $('#advise');
    if (a) a.onclick = guard(async () => {
      a.disabled = true; $('#advice').innerHTML = '<p class="muted">Reading SOPs and generating on the Pi. Detection stays available.</p>';
      try { this.advice = {id: r.id, html: answer(await api(`/api/inspections/${r.id}/advise`, {method: 'POST'}))}; }
      finally { a.disabled = false; if (this.current?.id === r.id) $('#advice').innerHTML = this.advice?.id === r.id ? this.advice.html : ''; }
    });
    if (this.advice?.id === r.id) $('#advice').innerHTML = this.advice.html;
  },
  decide: guard(async function (final) {
    const p = PAGES.inspect, r = p.current; if (!r) return;
    const note = $('#note').value;
    await api(`/api/inspections/${r.id}/decision`, {json: {final, note}});
    p.result({...r, final, note, action: null}); await poll();
  }),
  update(force) {
    if (!$('#kpis')) return;
    $('#auto').textContent = S.auto ? 'Stop auto mode' : 'Start auto mode'; $('#auto').classList.toggle('primary', S.auto);
    $('#alerts').innerHTML = [...S.stats.alerts, S.error, S.model.ready ? '' : S.model.error, S.training ? 'Training is running. Inspection is paused.' : ''].filter(Boolean).map(a => `<div class="alert">${esc(a)}</div>`).join('');
    $('#go').disabled = !S.model.ready || S.camera === 'none' || S.training;
    const c = S.stats.counts;
    const t = S.stats.total || 1;
    $('#kpis').innerHTML = `<div class="nums">${[['Inspected today', S.stats.total], ['Yield', S.stats.yield == null ? '–' : S.stats.yield + '%'], ['Rework', c.REWORK || 0], ['Reject', c.REJECT || 0], ['On hold', S.stats.pending]].map(([n, v]) => `<span><b>${v}</b>${n === 'Inspected today' ? 'Today' : n}</span>`).join('')}</div><div class="yieldbar">${['PASS','REWORK','REJECT','REVIEW'].map(k => `<i style="width:${100 * (c[k] || 0) / t}%;background:var(--${k})"></i>`).join('')}</div>`;
    const mode = $('#screen').dataset.mode;
    if ((mode === 'none' && S.camera !== 'none') || (mode === 'live' && S.camera === 'none')) this.screen(null);
    if (S.seq !== shownSeq) {
      const first = shownSeq === null; shownSeq = S.seq;
      if (S.last && view !== 'live') {
        if (!first && this.current?.id !== S.last.id) beep(S.last.verdict);
        this.screen(S.last); this.result(S.last);
      }
      this.film();
    } else if (force) this.film();
  },
  film: guard(async function () {
    const list = await api('/api/inspections?limit=14');
    const f = $('#film'); if (!f) return;
    f.innerHTML = list.map(r => `<button data-i="${r.id}" title="Part ${r.id}"><img src="/media/inspections/${encodeURIComponent(r.image)}" alt=""><span class="tag t-${r.final || 'REVIEW'}">${r.final || 'HOLD'}</span></button>`).join('');
    f.querySelectorAll('button').forEach(b => b.onclick = guard(async () => { const r = await api('/api/inspections/' + b.dataset.i); view = 'history'; PAGES.inspect.screen(r); PAGES.inspect.result(r); }));
  }),
  key(e) {
    if (e.code === 'Space') { e.preventDefault(); if (!$('#go').disabled) $('#go').click(); }
    const m = {p: 'PASS', w: 'REWORK', x: 'REJECT'}[e.key.toLowerCase()]; if (m) this.decide(m);
    if (e.key.toLowerCase() === 'l') $('#live').click();
  }
};

function answer(a) {
  return `<p class="muted">${a.llm ? `Llama on ExecuTorch · ${a.seconds}s · verify against the approved SOP` : 'Llama answer not generated'}</p><p class="advice">${esc(a.answer)}</p>` +
    (a.sources || []).map((s, i) => `<details class="src"><summary>[${i + 1}] ${esc(s.doc)} – ${esc(s.section)}</summary><p>${esc(s.text)}</p></details>`).join('');
}

/* ---------- shell ---------- */
async function poll() {
  S = await api('/api/state');
  $('#station').textContent = S.station;
  $('#chips').innerHTML = `<span class="chip ${S.camera === 'none' ? 'bad' : ''}"><i></i>Camera: ${esc(S.camera)}</span><span class="chip ${S.model.ready ? '' : 'bad'}"><i></i>${S.model.ready ? 'Model ' + esc(S.model.version) : 'No model'}</span>`;
  if (page === 'inspect') PAGES.inspect.update();
}
function route() {
  const next = location.hash.slice(1); PAGES[page]?.leave?.();
  page = PAGES[next] ? next : 'inspect';
  document.querySelectorAll('nav a').forEach(a => a.classList.toggle('on', a.hash === '#' + page));
  document.title = PAGES[page].title + ' · SteelSight'; $('#view').innerHTML = ''; $('#modal').innerHTML = '';
  guard(() => PAGES[page].mount($('#view')))();
}
async function boot() {
  try { await poll(); } catch { $('#view').textContent = 'Cannot reach the SteelSight service.'; return setTimeout(boot, 2000); }
  addEventListener('hashchange', route);
  addEventListener('keydown', e => {
    if ($('#modal').children.length) { if (e.key === 'Escape') PAGES[page].closeModal?.(); return; }
    if (/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
    if (e.target.tagName === 'BUTTON' && (e.code === 'Space' || e.key === 'Enter') && e.target.matches(':focus-visible')) return;
    if (page !== 'dataset' && (e.ctrlKey || e.metaKey || e.repeat)) return;
    PAGES[page].key?.(e);
  });
  addEventListener('keyup', e => PAGES[page].keyup?.(e));
  route();
  setInterval(() => poll().catch(() => $('#chips').innerHTML = '<span class="chip bad"><i></i>Service offline</span>'), 1000);
}
