const when = t => t ? new Date(t * 1000).toLocaleString([], {day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit'}) : '–';
const kv = rows => `<table>${rows.map(([k, v]) => `<tr><th>${k}</th><td>${esc(v ?? 'n/a')}</td></tr>`).join('')}</table>`;

PAGES.training = {
  title: 'Training',
  async mount(el) {
    el.innerHTML = `<div class="page"><div class="pagehead"><div><h1>Training</h1><p class="muted">Fine-tune on approved data while the line is idle.</p></div></div><div class="grid"><section class="panel"><h2>Night training schedule</h2><form id="sch"></form></section><section class="panel"><h2>Readiness</h2><div id="ready"></div></section><section class="panel wide"><h2>Training runs</h2><div id="runs" class="scroll"></div></section><section class="panel wide"><h2>Current log</h2><pre id="log">No run in this session.</pre></section></div></div>`;
    const d = await api('/api/training'), c = d.config;
    $('#sch').innerHTML = `<p class="row"><label><input type="checkbox" name="enabled" ${c.enabled ? 'checked' : ''}> Train automatically</label></p><p class="row" style="margin-top:10px">${['mon','tue','wed','thu','fri','sat','sun'].map(x => `<label><input type="checkbox" name="day" value="${x}" ${c.days.includes(x) ? 'checked' : ''}> ${x[0].toUpperCase() + x.slice(1)}</label>`).join('')}</p>
    <p class="row" style="margin-top:10px">Start <input type="time" name="start" value="${c.start}" required> End <input type="time" name="end" value="${c.end}" required></p><p class="row" style="margin-top:10px">Max epochs <input type="number" name="epochs" min="1" max="500" value="${c.epochs}"> Min new images <input type="number" name="min_new_images" min="1" value="${c.min_new_images}"></p><p style="margin-top:12px"><button class="primary">Save schedule</button></p>`;
    $('#sch').onsubmit = guard(async e => { e.preventDefault(); const f = new FormData(e.target); await api('/api/training/schedule', {json: {enabled: f.has('enabled'), days: f.getAll('day'), start: f.get('start'), end: f.get('end'), epochs: +f.get('epochs'), min_new_images: +f.get('min_new_images')}}); toast('Schedule saved'); });
    await this.refresh(); this.timer = setInterval(guard(() => this.refresh()), 5000);
  },
  async refresh() {
    const d = await api('/api/training'); if (!$('#ready')) return; const s = d.dataset;
    $('#ready').innerHTML = kv([['Approved images', s.approved], ['Train / validation / test', `${s.train} / ${s.val} / ${s.test}`], ['Waiting for review', s.labeled], ['New since last training', `${s.new_since_training} (needs ${d.config.min_new_images})`], ['State', d.running ? 'Training now' : 'Idle']]) +
      `<p class="row" style="margin-top:12px"><button id="now" ${d.running ? 'disabled' : ''}>Train now</button><button id="stop" ${d.running ? '' : 'disabled'}>Cancel run</button><button id="back">Roll back model</button></p><p class="muted" style="margin-top:10px">A new model goes live only if mAP50 does not fall and no class loses more than ${d.config.max_recall_drop * 100} points of recall on the validation images.</p>`;
    $('#now').onclick = guard(async () => { if (confirm('Training uses most of the Pi and pauses inspection. Start now?')) { await api('/api/training/start', {method: 'POST'}); await this.refresh(); } });
    $('#stop').onclick = guard(async () => { await api('/api/training/cancel', {method: 'POST'}); await this.refresh(); });
    $('#back').onclick = guard(async () => { if (confirm('Restore the previous model?')) { await api('/api/training/rollback', {method: 'POST'}); toast('Previous model restored'); } });
    $('#runs').innerHTML = d.runs.length ? `<table><tr><th>Run</th><th>Started</th><th>Trigger</th><th>Dataset</th><th>mAP50 (new / live)</th><th>Result</th><th>Reason</th></tr>${d.runs.map(r => `<tr><td>${r.id}</td><td>${when(r.started)}</td><td>${r.trigger}</td><td>${r.version ? 'v' + r.version + ', ' : ''}${r.images ?? '–'}</td><td>${r.metrics ? r.metrics.map50.toFixed(3) : '–'} / ${r.baseline ? r.baseline.map50.toFixed(3) : '–'}</td><td>${r.status}</td><td>${esc(r.message || '')}</td></tr>`).join('')}</table>` : '<p class="muted">No training runs yet.</p>';
    if (d.log) $('#log').textContent = d.log;
  },
  leave() { clearInterval(this.timer); }
};

PAGES.reports = {
  title: 'Reports', days: 7,
  async mount(el) {
    const r = await api('/api/reports?days=' + this.days); if (page !== 'reports') return;
    const col = {PASS: 'var(--PASS)', REWORK: 'var(--REWORK)', REJECT: 'var(--REJECT)', REVIEW: 'var(--REVIEW)'};
    const mx = Math.max(1, ...r.trend.map(b => b.PASS + b.REWORK + b.REJECT + b.REVIEW)), hm = Math.max(1, ...r.heatmap.flat()), pm = Math.max(1, ...r.pareto.map(p => p[1]));
    el.innerHTML = `<div class="page"><div class="pagehead"><div><h1>Quality report</h1><p class="muted">${esc(S.station)}</p></div><select id="days">${[[1,'Last 24 hours'],[7,'Last 7 days'],[30,'Last 30 days'],[90,'Last 90 days']].map(([v,n]) => `<option value="${v}" ${v === this.days ? 'selected' : ''}>${n}</option>`).join('')}</select><a class="btn" href="/api/reports.csv?days=${this.days}">Download CSV</a><button class="primary" id="print">Print or save PDF</button></div>
    <div class="metrics">${[['Parts', r.total], ['Yield', r.yield == null ? '–' : r.yield + '%'], ['Reject', r.final.REJECT || 0], ['Rework', r.final.REWORK || 0], ['Operator overrides', r.overrides], ['Inference p50', r.latency_p50 == null ? '–' : r.latency_p50 + ' ms'], ['Inference p95', r.latency_p95 == null ? '–' : r.latency_p95 + ' ms']].map(([n, v]) => `<div><b>${v}</b><span>${n}</span></div>`).join('')}</div>
    <div class="grid"><section class="panel"><h2>Defects by type</h2>${r.pareto.map(([c, n]) => `<div class="bar"><span>${nice(c)}</span><div><i style="width:${100 * n / pm}%;background:${color(c)}"></i></div><b>${n}</b></div>`).join('') || '<p class="muted">No defects in this period.</p>'}</section>
    <section class="panel"><h2>Outcomes over time</h2><div class="chart">${r.trend.map(b => `<div class="col" title="${b.label}: pass ${b.PASS}, rework ${b.REWORK}, reject ${b.REJECT}, hold ${b.REVIEW}">${Object.keys(col).map(k => `<i style="height:${100 * b[k] / mx}%;background:${col[k]}"></i>`).join('')}</div>`).join('')}</div><p class="muted row" style="justify-content:space-between"><span>${r.trend[0]?.label || ''}</span><span>${r.trend.at(-1)?.label || ''}</span></p><p class="row">${Object.keys(col).map(k => `<span class="tag t-${k}">${k}</span>`).join('')}</p></section>
    <section class="panel"><h2>Where defects occur on the image</h2><div class="heat">${r.heatmap.flat().map(n => `<i title="${n}" style="${n ? `background:rgba(196,21,31,${.18 + .82 * n / hm})` : ''}"></i>`).join('')}</div><p class="muted" style="margin-top:8px">Left to right is across the camera frame. Assumes a fixed camera.</p></section>
    <section class="panel"><h2>Detected patterns</h2>${r.patterns.map(p => `<div class="finding"><b>${p.type}</b><br>${esc(p.text)}</div>`).join('') || '<p class="muted">No pattern passes the evidence thresholds yet.</p>'}</section>
    <section class="panel wide"><div class="row"><h2 class="grow" style="margin:0">Why is this happening? (SOP analysis)</h2><button id="why" ${r.pareto.length ? '' : 'disabled'}>Generate with Llama</button></div><div id="whyout" style="margin-top:10px"><p class="muted">Llama explains probable causes using the logged figures and your SOP documents.</p></div></section>
    <section class="panel wide"><h2>Inspection log (latest 100)</h2><div class="scroll"><table><tr><th>Part</th><th>Time</th><th>Batch</th><th>System</th><th>Final</th><th>Severity</th><th>Defects</th></tr>${r.recent.map(x => `<tr><td>${x.id}</td><td>${when(x.ts)}</td><td>${esc(x.batch)}</td><td>${x.verdict}</td><td><span class="tag t-${x.final || 'REVIEW'}">${x.final || 'PENDING'}</span></td><td>${x.severity}</td><td>${x.defects.map(d => nice(d.cls)).join(', ') || '–'}</td></tr>`).join('')}</table></div></section></div></div>`;
    $('#days').onchange = e => { this.days = +e.target.value; route(); };
    $('#print').onclick = () => print();
    $('#why').onclick = guard(async e => { const b = e.target; b.disabled = true; $('#whyout').innerHTML = '<p class="muted">Generating on the Pi…</p>'; try { const a = await api('/api/reports/explain?days=' + this.days, {method: 'POST'}); if ($('#whyout')) $('#whyout').innerHTML = answer(a); } finally { b.disabled = false; } });
  }
};

PAGES.knowledge = {
  title: 'SOP Advisor',
  async mount(el) {
    const a = await api('/api/advisor'); if (page !== 'knowledge') return;
    el.innerHTML = `<div class="page"><div class="pagehead"><div><h1>SOP advisor</h1><p class="muted">Answers are grounded in the documents on this device.</p></div></div><div class="grid"><section class="panel"><h2>Ask your factory documents</h2><p class="muted">${a.ready ? 'Llama is ready on ' + esc(a.runtime) : 'Llama is not installed yet. Questions return matching SOP sections only.'}</p>
    <form id="ask" style="margin:10px 0;display:grid;gap:8px"><textarea id="q" rows="3" placeholder="What should I check when scratches keep appearing at the same position?"></textarea><div><button class="primary">Ask</button></div></form><div id="out"></div></section>
    <section class="panel"><div class="row"><h2 class="grow" style="margin:0">Documents (${a.docs.length})</h2><label class="btn">Add .md or .txt<input id="doc" type="file" accept=".md,.txt" hidden></label></div>${a.docs.map(d => `<details class="src"><summary>${esc(d.title)}</summary><p>${esc(d.text)}</p></details>`).join('')}</section></div></div>`;
    $('#ask').onsubmit = guard(async e => { e.preventDefault(); const b = e.target.querySelector('button'); b.disabled = true; $('#out').innerHTML = '<p class="muted">Working on the Pi…</p>'; try { const r = await api('/api/advisor/ask', {json: {question: $('#q').value}}); if ($('#out')) $('#out').innerHTML = answer(r); } finally { b.disabled = false; } });
    $('#doc').onchange = guard(async e => { const f = new FormData(); f.append('file', e.target.files[0]); await api('/api/advisor/upload', {method: 'POST', body: f}); toast('Document added'); route(); });
  }
};

PAGES.system = {
  title: 'System',
  async mount(el) {
    el.innerHTML = `<div class="page"><div class="pagehead"><div><h1>System</h1><p class="muted">Device health and the two AI pipelines.</p></div></div><div class="grid"><section class="panel"><h2>Device health</h2><div id="hw"></div></section><section class="panel"><h2>AI pipelines</h2><div id="ai"></div></section></div></div>`;
    const go = async () => { const s = await api('/api/system'); if (!$('#hw')) return;
      $('#hw').innerHTML = kv([['CPU temperature', s.temp_c == null ? null : s.temp_c.toFixed(1) + ' °C'], ['Load (1 min) / cores', `${s.load} / ${s.cores}`], ['RAM free / total', `${s.ram_free_mb} / ${s.ram_total_mb} MB`], ['Disk free', s.disk_free_gb + ' GB'], ['Camera', s.camera]]);
      $('#ai').innerHTML = kv([['Vision', `YOLOv8n, ONNX Runtime, Arm CPU, ${s.detector_threads} threads`], ['Vision model', s.model], ['Advisor', 'Llama via ' + s.llama.runtime], ['Advisor status', s.llama.ready ? (s.llama.busy ? 'Generating' : 'Ready') : 'Missing: ' + s.llama.missing.join(', ')], ['SOP documents', s.llama.documents], ['Millimetre calibration', s.px_per_mm ? s.px_per_mm + ' px/mm' : 'Not calibrated']]); };
    await go(); this.timer = setInterval(guard(go), 3000);
  },
  leave() { clearInterval(this.timer); }
};
