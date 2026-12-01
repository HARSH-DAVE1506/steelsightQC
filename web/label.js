/* Labelling studio: Annotate, Review, Versions. */
const ICONS = {
  select: '<path d="M6 3l12 9-5.5 1L15 19l-3 1.4-2.6-6L6 17z"/>', box: '<path d="M4 9V5h4M16 5h4v4M20 15v4h-4M8 19H4v-4M12 9v6M9 12h6"/>',
  pan: '<path d="M12 3v18M3 12h18M12 3l-2.5 2.5M12 3l2.5 2.5M12 21l-2.5-2.5M12 21l2.5-2.5M3 12l2.5-2.5M3 12l2.5 2.5M21 12l-2.5-2.5M21 12l-2.5 2.5"/>',
  crop: '<path d="M7 2v15h15M2 7h15v15"/>', undo: '<path d="M9 7L4 12l5 5M4 12h10a6 6 0 016 6"/>', redo: '<path d="M15 7l5 5-5 5M20 12H10a6 6 0 00-6 6"/>',
  eye: '<path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12z"/><circle cx="12" cy="12" r="2.5"/>', help: '<path d="M9 9a3 3 0 115 2c-1.4 1-2 1.5-2 3M12 18v.1"/>'};
const icon = n => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[n]}</svg>`;
const STATUS = {unlabeled: 'To label', labeled: 'Needs review', approved: 'Approved', changes: 'Changes requested', skipped: 'Skipped'};
const SHORTCUTS = [['Select tool', 'V'], ['Draw box tool', 'B'], ['Pan tool', 'H'], ['Hold to pan', 'Space'], ['Crop tool', 'C'], ['Choose or change class', '1 – 6'], ['Next box', 'Tab'], ['Move box (10 px with Shift)', 'Arrow keys'], ['Delete box', 'Del'], ['Copy / paste boxes', 'Ctrl C / V'], ['Duplicate box', 'Ctrl D'], ['Undo / redo', 'Z / Shift Z'], ['Previous / next image', 'A / D'], ['Zoom in / out', '+ / −'], ['Fit to screen', 'F'], ['Show or hide boxes', 'O'], ['Save and next', 'Enter'], ['Mark as good part', 'G'], ['Skip image', 'S'], ['Approve', 'R'], ['Request changes', 'Q'], ['Show this list', '?']];

PAGES.dataset = {
  title: 'Labelling', tab: 'annotate', filter: '', split: '', cls: '', tool: 'box', clip: [], picked: new Set(),
  async mount(el) {
    this.cls ||= Object.keys(S.classes)[0]; this.el = el; this.cur = null; this.dirty = false; this.picked = new Set(); this.show = true;
    await this.fetch(); if (page === 'dataset') this.render();
  },
  leave() { this.ro?.disconnect(); this.closeModal(); },
  leaveOk() { return !this.dirty || confirm('Discard unsaved box changes?'); },
  async fetch() { const d = await api('/api/dataset'); this.all = d.items; this.stats = d.stats; this.ratio = d.split_ratio; },
  list() { return this.all.filter(i => (!this.filter || i.status === this.filter) && (!this.split || i.split === this.split) && (!this.cls_f || i.boxes.some(b => b.cls === this.cls_f))); },
  render() {
    this.ro?.disconnect();
    const s = this.stats, tabs = [['annotate', 'Annotate'], ['review', `Review${s.labeled ? ` (${s.labeled})` : ''}`], ['versions', 'Versions and export']];
    this.el.innerHTML = `<div class="studio"><div class="studiobar"><div class="seg">${tabs.map(([k, n]) => `<button class="${this.tab === k ? 'on' : ''}" data-tab="${k}">${n}</button>`).join('')}</div>
      <span class="muted small">${s.total} images, ${s.approved} approved, ${s.unlabeled} to label</span><span class="grow"></span>
      <button id="hist">Import from inspection history</button><button id="camcap">Capture from camera</button><label class="btn primary">Upload images<input id="up" type="file" accept="image/*" multiple hidden></label></div><div id="body" style="flex:1;min-height:0;overflow:auto"></div></div>`;
    this.el.querySelectorAll('[data-tab]').forEach(b => b.onclick = () => { if (!this.leaveOk()) return; this.dirty = false; this.tab = b.dataset.tab; this.picked.clear(); this.render(); });
    $('#hist').onclick = () => this.historyDialog(); $('#camcap').onclick = () => this.cameraDialog();
    $('#up').onchange = guard(async e => { const files = [...e.target.files]; let a = 0, d = 0, x = 0;
      for (let i = 0; i < files.length; i += 20) { const f = new FormData(); files.slice(i, i + 20).forEach(v => f.append('files', v)); const r = await api('/api/dataset/upload', {method: 'POST', body: f}); a += r.added; d += r.duplicates; x += r.unreadable; }
      toast(`${a} added, ${d} duplicates ignored${x ? `, ${x} unreadable` : ''}`); await this.reload(); });
    this[this.tab]();
  },
  async reload() { await this.fetch(); if (page !== 'dataset') return; const keep = this.cur?.id, dirty = this.dirty, boxes = this.boxes; this.render(); if (dirty && this.cur?.id === keep) { this.boxes = boxes; this.dirty = true; this.refresh(); } },

  /* ----- annotate ----- */
  annotate() {
    const opts = (v, list) => list.map(([a, b]) => `<option value="${a}" ${a === v ? 'selected' : ''}>${b}</option>`).join('');
    $('#body').innerHTML = `<div class="work" style="height:100%">
    <section class="assets"><div class="filters"><select id="fst" aria-label="Status">${opts(this.filter, [['', 'All statuses'], ...Object.entries(STATUS)])}</select><div class="row" style="flex-wrap:nowrap"><select id="fsp" class="grow" aria-label="Split">${opts(this.split, [['', 'All splits'], ['train', 'Train'], ['val', 'Validation'], ['test', 'Test']])}</select><select id="fcl" class="grow" aria-label="Class filter" style="min-width:0">${opts(this.cls_f || '', [['', 'All classes'], ...Object.keys(S.classes).map(c => [c, nice(c)])])}</select></div></div><div class="queue" id="queue"></div></section>
    <div class="tools" role="toolbar" aria-label="Tools">${[['select', 'Select (V)'], ['box', 'Draw box (B)'], ['pan', 'Pan (H)'], ['crop', 'Crop (C)']].map(([k, t]) => `<button class="quiet" data-tool="${k}" title="${t}" aria-label="${t}">${icon(k)}</button>`).join('')}<hr>
      <button class="quiet" id="undo" title="Undo (Z)" aria-label="Undo">${icon('undo')}</button><button class="quiet" id="redo" title="Redo (Shift Z)" aria-label="Redo">${icon('redo')}</button><button class="quiet" id="eye" title="Show or hide boxes (O)" aria-label="Show or hide boxes">${icon('eye')}</button><hr><button class="quiet" id="help" title="Keyboard shortcuts (?)" aria-label="Keyboard shortcuts">${icon('help')}</button></div>
    <div id="pad"><canvas></canvas><div class="float pos" id="pos">No image</div><div class="float zoom"><button class="quiet" id="zo" aria-label="Zoom out">−</button><span id="zl" style="min-width:44px;text-align:center">100%</span><button class="quiet" id="zi" aria-label="Zoom in">+</button><button class="quiet" id="fit">Fit</button><button class="quiet" id="one">1:1</button></div><div id="cropui"></div></div>
    <aside class="inspector"><div class="scroller">
      <section><div class="row" style="flex-wrap:nowrap"><button id="prev" aria-label="Previous image">‹</button><div class="grow" style="text-align:center" id="nav"></div><button id="next" aria-label="Next image">›</button></div></section>
      <section id="flow"></section>
      <section><h2>Defect class</h2><div id="classes"></div></section>
      <section><div class="row" style="margin-bottom:8px"><h2 class="grow">Boxes</h2><button id="pre">Suggest with model</button></div><div id="boxlist"></div></section>
      <section id="meta"></section></div>
      <div class="actions"><button class="primary full" id="save">Save and next <kbd>Enter</kbd></button><button id="good">Good part <kbd>G</kbd></button><button id="skip">Skip <kbd>S</kbd></button><button id="ok">Approve <kbd>R</kbd></button><button id="no">Request changes <kbd>Q</kbd></button></div></aside></div>`;
    this.cv = $('#pad canvas'); this.crop = null;
    for (const [id, key] of [['fst', 'filter'], ['fsp', 'split'], ['fcl', 'cls_f']]) $('#' + id).onchange = e => { if (!this.leaveOk()) { e.target.value = this[key] || ''; return; } this.dirty = false; this[key] = e.target.value; this.fillQueue(); this.open(this.list()[0]); };
    this.el.querySelectorAll('[data-tool]').forEach(b => b.onclick = () => this.setTool(b.dataset.tool));
    const on = (id, fn) => $('#' + id).onclick = fn;
    on('undo', () => this.undo()); on('redo', () => this.redo()); on('eye', () => { this.show = !this.show; this.draw(); }); on('help', () => this.helpDialog());
    on('zi', () => this.zoom(1.25)); on('zo', () => this.zoom(.8)); on('fit', () => { this.fit(); this.draw(); }); on('one', () => this.zoom(1 / this.z));
    on('prev', () => this.step(-1)); on('next', () => this.step(1)); on('save', () => this.save('labeled')); on('good', () => this.goodPart()); on('skip', () => this.save('skipped'));
    on('ok', () => this.verdict(true)); on('no', () => this.verdict(false));
    on('pre', guard(async () => { const it = this.cur; if (!it) return; const r = await api(`/api/dataset/${it.id}/prelabel`, {method: 'POST'}); if (this.cur !== it) return; if (this.boxes.length && !confirm('Replace the current boxes with model suggestions?')) return; this.push(); this.boxes = r.boxes; this.sel = -1; this.dirty = true; this.refresh(); toast(r.boxes.length + ' suggestions. Check each box before saving.'); }));
    this.bind(); this.ro = new ResizeObserver(() => { this.size(); this.fit(); this.draw(); }); this.ro.observe($('#pad'));
    this.setTool(this.tool); this.fillQueue();
    const l = this.list(); this.open(l.find(i => i.id === this.cur?.id) || l.find(i => i.status === 'unlabeled') || l[0]);
  },
  fillQueue() {
    const l = this.list();
    $('#queue').innerHTML = l.slice(0, 400).map(i => `<button data-i="${i.id}"><img loading="lazy" src="/media/dataset/${i.file}" alt=""><span><span class="st st-${i.status}">${STATUS[i.status]}</span><span class="small">#${i.id}, ${i.split}, ${i.boxes.length} box${i.boxes.length === 1 ? '' : 'es'}</span></span></button>`).join('') + (l.length > 400 ? `<p class="small muted" style="padding:10px">Showing 400 of ${l.length}. Use the filters.</p>` : '') || '<p class="muted" style="padding:14px">No images match. Upload, capture, or import from inspection history.</p>';
    $('#queue').querySelectorAll('button').forEach(b => b.onclick = () => { if (this.leaveOk()) this.open(this.all.find(i => i.id == b.dataset.i)); });
  },
  open(item) {
    this.cur = item || null; this.boxes = item ? structuredClone(item.boxes) : []; this.sel = -1; this.hist = []; this.fut = []; this.dirty = false; this.img = null; this.cancelCrop();
    $('#queue').querySelectorAll('button').forEach(b => { const on = b.dataset.i == item?.id; b.classList.toggle('on', on); if (on) b.scrollIntoView({block: 'nearest'}); });
    if (item) { const im = new Image(); im.onload = () => { if (this.cur === item && this.cv?.isConnected) { this.img = im; this.size(); this.fit(); this.refresh(); } }; im.src = '/media/dataset/' + item.file; }
    this.refresh();
  },
  setTool(t) { this.tool = t; if (t !== 'crop') this.cancelCrop(); this.el.querySelectorAll('[data-tool]').forEach(b => b.classList.toggle('on', b.dataset.tool === t)); this.cursor(); if (t === 'crop') this.cropUI(); this.draw(); },
  cursor(c) { if (this.cv) this.cv.style.cursor = c || ({select: 'default', box: 'crosshair', pan: 'grab', crop: 'crosshair'})[this.space ? 'pan' : this.tool]; },
  size() { const p = $('#pad'); if (p && this.cv) { this.cv.width = p.clientWidth; this.cv.height = p.clientHeight; } },
  fit() { if (!this.img) return; this.z = Math.min((this.cv.width - 48) / this.img.width, (this.cv.height - 96) / this.img.height); this.ox = (this.cv.width - this.img.width * this.z) / 2; this.oy = (this.cv.height - this.img.height * this.z) / 2 - 12; },
  zoom(k, x = this.cv.width / 2, y = this.cv.height / 2) { if (!this.img) return; const z = Math.min(40, Math.max(.05, this.z * k)); this.ox = x - (x - this.ox) * z / this.z; this.oy = y - (y - this.oy) * z / this.z; this.z = z; this.draw(); },
  scr(b) { return [this.ox + b[0] * this.z, this.oy + b[1] * this.z, this.ox + b[2] * this.z, this.oy + b[3] * this.z]; },
  handles(b) { const [a, c, d, e] = this.scr(b), mx = (a + d) / 2, my = (c + e) / 2; return [[a, c, 'lt'], [mx, c, 't'], [d, c, 'rt'], [d, my, 'r'], [d, e, 'rb'], [mx, e, 'b'], [a, e, 'lb'], [a, my, 'l']]; },
  draw(mouse) {
    const x = this.cv?.getContext('2d'); if (!x) return; const W = this.cv.width, H = this.cv.height; x.clearRect(0, 0, W, H);
    if (mouse !== undefined) this.mouse = mouse;
    if (!this.img) return;
    x.imageSmoothingEnabled = this.z < 3; x.drawImage(this.img, this.ox, this.oy, this.img.width * this.z, this.img.height * this.z);
    $('#zl').textContent = Math.round(this.z * 100) + '%';
    if (this.show) this.boxes.forEach((b, i) => {
      const [a, c, d, e] = this.scr(b.box), s = i === this.sel;
      x.fillStyle = color(b.cls) + (s ? '33' : '14'); x.fillRect(a, c, d - a, e - c); x.strokeStyle = color(b.cls); x.lineWidth = s ? 2.5 : 1.5; x.setLineDash(b.conf ? [6, 4] : []); x.strokeRect(a, c, d - a, e - c); x.setLineDash([]);
      x.font = '500 12px Plex, sans-serif'; const t = `${i + 1} ${nice(b.cls)}${b.conf ? ` ${Math.round(b.conf * 100)}%` : ''}`, ty = c > 19 ? c - 18 : c; x.fillStyle = color(b.cls); x.fillRect(a - 1, ty, x.measureText(t).width + 12, 18); x.fillStyle = '#111'; x.fillText(t, a + 5, ty + 13);
      if (s) for (const [px, py] of this.handles(b.box)) { x.fillStyle = '#fff'; x.strokeStyle = '#111'; x.lineWidth = 1; x.fillRect(px - 4, py - 4, 8, 8); x.strokeRect(px - 4, py - 4, 8, 8); }
    });
    if (this.crop) { const [a, c, d, e] = this.scr(this.crop); x.fillStyle = 'rgba(0,0,0,.6)'; x.beginPath(); x.rect(0, 0, W, H); x.rect(a, c, d - a, e - c); x.fill('evenodd'); x.strokeStyle = '#fff'; x.lineWidth = 1.5; x.strokeRect(a, c, d - a, e - c); }
    if (this.mouse && (this.tool === 'box' || this.tool === 'crop') && !this.space) { x.strokeStyle = 'rgba(255,255,255,.45)'; x.lineWidth = 1; x.beginPath(); x.moveTo(this.mouse[0] + .5, 0); x.lineTo(this.mouse[0] + .5, H); x.moveTo(0, this.mouse[1] + .5); x.lineTo(W, this.mouse[1] + .5); x.stroke(); }
  },
  refresh() {
    if (!$('#classes')) return; const it = this.cur, l = this.list(), n = l.findIndex(i => i.id === it?.id);
    $('#nav').innerHTML = it ? `<b>Image #${it.id}</b><div class="small muted">${n + 1} of ${l.length}${this.dirty ? ', unsaved' : ''}</div>` : '<span class="muted">No image</span>';
    const stage = it ? ({unlabeled: 0, skipped: 0, labeled: 1, changes: 1, approved: 2})[it.status] : -1;
    $('#flow').innerHTML = it ? `<div class="steps"><div class="${stage >= 1 ? 'done' : ''}">1. Label</div><div class="${it.status === 'changes' ? 'no' : stage >= 1 ? 'done' : ''}">2. Review</div><div class="${stage === 2 ? 'ok' : ''}">3. Approved</div></div><p style="margin-top:9px"><span class="st st-${it.status}">${STATUS[it.status]}</span>${it.reviewer ? `<span class="small muted"> by ${esc(it.reviewer)}</span>` : ''}</p>${it.review_note ? `<p class="small" style="margin-top:4px">Reviewer note: ${esc(it.review_note)}</p>` : ''}` : '';
    $('#classes').innerHTML = Object.keys(S.classes).map((c, i) => `<button class="quiet cls ${c === this.cls ? 'on' : ''}" data-c="${c}"><i class="dot" style="background:${color(c)}"></i><span>${nice(c)}</span><kbd>${i + 1}</kbd></button>`).join('');
    $('#classes').querySelectorAll('button').forEach(b => b.onclick = () => this.setClass(b.dataset.c));
    $('#boxlist').innerHTML = this.boxes.map((b, i) => `<div class="objrow"><button class="quiet obj ${i === this.sel ? 'on' : ''}" data-b="${i}"><i class="dot" style="background:${color(b.cls)}"></i><span>${i + 1}. ${nice(b.cls)}</span><span class="small muted" style="flex:none">${Math.round(b.box[2] - b.box[0])}×${Math.round(b.box[3] - b.box[1])}</span></button><button class="quiet x" data-x="${i}" aria-label="Delete box ${i + 1}">×</button></div>`).join('') || '<p class="small muted">No boxes yet. Draw one box around each defect.</p>';
    $('#boxlist').querySelectorAll('[data-b]').forEach(b => b.onclick = () => { this.sel = +b.dataset.b; this.setTool('select'); this.refresh(); });
    $('#boxlist').querySelectorAll('[data-x]').forEach(b => b.onclick = () => this.remove(+b.dataset.x));
    $('#meta').innerHTML = it ? `<h2>Image details</h2><table><tr><th>Size</th><td>${it.width} × ${it.height}</td></tr><tr><th>Source</th><td>${esc(it.source)}${it.inspection_id ? `, part ${it.inspection_id}` : ''}${it.parent_id ? ` of #${it.parent_id}` : ''}</td></tr><tr><th>Split</th><td><select id="setsplit">${[['train', 'Train'], ['val', 'Validation'], ['test', 'Test']].map(([v, t]) => `<option value="${v}" ${v === it.split ? 'selected' : ''}>${t}</option>`).join('')}</select></td></tr>${it.blur < 40 ? '<tr><th>Quality</th><td>Possibly blurred</td></tr>' : ''}</table>` : '';
    const sp = $('#setsplit'); if (sp) sp.onchange = guard(async e => { if (!confirm('Changing the split can make model scores misleading if this image was used before. Its crops move with it. Continue?')) { e.target.value = it.split; return; } await api(`/api/dataset/${it.id}/split`, {json: {split: e.target.value}}); await this.reload(); });
    for (const id of ['save', 'good', 'skip', 'pre']) $('#' + id).disabled = !it;
    $('#ok').disabled = !it || this.dirty || !['labeled', 'changes'].includes(it.status); $('#no').disabled = !it || this.dirty || !['labeled', 'approved'].includes(it.status);
    this.draw();
  },
  setClass(c) { this.cls = c; if (this.boxes[this.sel]) { this.push(); this.boxes[this.sel].cls = c; delete this.boxes[this.sel].conf; this.dirty = true; } this.refresh(); },
  push(snap = structuredClone(this.boxes)) { this.hist.push(snap); if (this.hist.length > 100) this.hist.shift(); this.fut = []; },
  undo() { if (this.hist?.length) { this.fut.push(this.boxes); this.boxes = this.hist.pop(); this.sel = -1; this.dirty = true; this.refresh(); } },
  redo() { if (this.fut?.length) { this.hist.push(this.boxes); this.boxes = this.fut.pop(); this.sel = -1; this.dirty = true; this.refresh(); } },
  remove(i) { if (!this.boxes[i]) return; this.push(); this.boxes.splice(i, 1); this.sel = -1; this.dirty = true; this.refresh(); },
  offset(b) { const w = b.box[2] - b.box[0], h = b.box[3] - b.box[1], x = Math.max(0, Math.min(this.img.width - w, b.box[0] + 12)), y = Math.max(0, Math.min(this.img.height - h, b.box[1] + 12)); return {cls: b.cls, box: [x, y, x + w, y + h]}; },
  cropUI() { $('#cropui').innerHTML = `<div class="cropbar"><span class="small">${this.crop ? `${Math.round(this.crop[2] - this.crop[0])} × ${Math.round(this.crop[3] - this.crop[1])} px` : 'Drag over the area to keep'}</span><button class="primary" id="docrop" ${this.crop ? '' : 'disabled'}>Create cropped copy</button><button id="nocrop">Cancel</button></div>`; $('#nocrop').onclick = () => this.setTool('select');
    $('#docrop').onclick = guard(async () => { if (this.dirty) return toast('Save your boxes before cropping.'); const r = await api(`/api/dataset/${this.cur.id}/crop`, {json: {rect: this.crop}}); this.setTool('select'); this.filter = this.split = this.cls_f = ''; await this.fetch(); this.render(); this.open(this.all.find(i => i.id === r.id)); toast('Cropped copy created. The original is unchanged.'); }); },
  cancelCrop() { this.crop = null; const u = $('#cropui'); if (u) u.innerHTML = ''; },
  bind() {
    const cv = this.cv; let drag = null;
    const at = e => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
    const img = ([x, y]) => [Math.min(this.img.width, Math.max(0, (x - this.ox) / this.z)), Math.min(this.img.height, Math.max(0, (y - this.oy) / this.z))];
    const rect = (a, b) => [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
    const handleAt = p => this.show && this.boxes[this.sel] && this.handles(this.boxes[this.sel].box).find(h => Math.hypot(p[0] - h[0], p[1] - h[1]) < 9);
    const boxAt = p => { let hit = -1, area = Infinity; if (this.show) this.boxes.forEach((b, i) => { const [a, c, d, e] = this.scr(b.box), ar = (d - a) * (e - c); if (p[0] >= a && p[0] <= d && p[1] >= c && p[1] <= e && ar < area) { hit = i; area = ar; } }); return hit; };
    cv.onpointerdown = e => {
      if (!this.img) return; cv.setPointerCapture(e.pointerId); const p = at(e);
      if (this.tool === 'pan' || this.space || e.button === 1 || e.shiftKey) { drag = {t: 'pan', p, o: [this.ox, this.oy]}; this.cursor('grabbing'); return; }
      if (e.button !== 0) return;
      if (this.tool === 'crop') { drag = {t: 'crop', s: img(p)}; this.crop = null; return; }
      const before = structuredClone(this.boxes), h = handleAt(p);
      if (h) drag = {t: 'size', h: h[2], b: [...this.boxes[this.sel].box], before};
      else if (this.tool === 'select') { this.sel = boxAt(p); if (this.sel >= 0) drag = {t: 'move', s: img(p), b: [...this.boxes[this.sel].box], before}; this.refresh(); }
      else { const q = img(p); this.show = true; this.boxes.push({cls: this.cls, box: [...q, ...q]}); this.sel = this.boxes.length - 1; drag = {t: 'new', s: q, before}; }
    };
    cv.onpointermove = e => {
      if (!this.img) return; const p = at(e), q = img(p); $('#pos').textContent = `x ${Math.round(q[0])}, y ${Math.round(q[1])}`;
      if (!drag) { const h = handleAt(p); this.cursor(h ? ({lt: 'nwse', rb: 'nwse', rt: 'nesw', lb: 'nesw', t: 'ns', b: 'ns', l: 'ew', r: 'ew'})[h[2]] + '-resize' : this.tool === 'select' && boxAt(p) >= 0 ? 'move' : null); return this.draw(p); }
      this.mouse = p;
      if (drag.t === 'pan') { this.ox = drag.o[0] + p[0] - drag.p[0]; this.oy = drag.o[1] + p[1] - drag.p[1]; return this.draw(); }
      if (drag.t === 'crop') { this.crop = rect(drag.s, q); return this.draw(); }
      const b = this.boxes[this.sel]; drag.moved = true; this.dirty = true;
      if (drag.t === 'new') b.box = rect(drag.s, q);
      else if (drag.t === 'size') { const n = [...drag.b]; if (drag.h.includes('l')) n[0] = q[0]; if (drag.h.includes('r')) n[2] = q[0]; if (drag.h.includes('t')) n[1] = q[1]; if (drag.h.includes('b')) n[3] = q[1]; b.box = rect([n[0], n[1]], [n[2], n[3]]); delete b.conf; }
      else { const dx = Math.max(-drag.b[0], Math.min(this.img.width - drag.b[2], q[0] - drag.s[0])), dy = Math.max(-drag.b[1], Math.min(this.img.height - drag.b[3], q[1] - drag.s[1])); b.box = [drag.b[0] + dx, drag.b[1] + dy, drag.b[2] + dx, drag.b[3] + dy]; }
      this.draw();
    };
    cv.onpointerup = cv.onpointercancel = () => {
      const d = drag; drag = null; if (!d) return; this.cursor();
      if (d.t === 'crop') { if (this.crop && (this.crop[2] - this.crop[0] < 32 || this.crop[3] - this.crop[1] < 32)) this.crop = null; this.cropUI(); return this.draw(); }
      if (d.t === 'pan') return;
      const b = this.boxes[this.sel];
      if (b && (b.box[2] - b.box[0] < 3 || b.box[3] - b.box[1] < 3)) { this.boxes = d.before; this.sel = -1; } else if (d.moved) this.push(d.before);
      this.refresh();
    };
    cv.onpointerleave = () => this.draw(null);
    cv.onwheel = e => { e.preventDefault(); this.zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, ...at(e)); };
  },
  async after(id, next) { await this.fetch(); if (page !== 'dataset') return; this.dirty = false; this.render(); const l = this.list(); this.open(l.find(i => i.id === (next ?? id)) || l[0]); },
  save: guard(async function (status, good) {
    const t = PAGES.dataset, it = t.cur; if (!it) return;
    if (status === 'labeled' && !t.boxes.length && !good) return toast('No boxes. If this part has no defect, choose Good part.');
    const l = t.list(), n = l.findIndex(i => i.id === it.id), nx = l.slice(n + 1).find(i => i.status === 'unlabeled') || l[n + 1];
    await api('/api/dataset/' + it.id, {method: 'PUT', json: {boxes: t.boxes, status}}); toast(status === 'skipped' ? 'Skipped' : 'Saved. Waiting for review.'); await t.after(it.id, nx?.id);
  }),
  goodPart() { if (this.boxes.length && !confirm('Remove all boxes and mark this as a defect-free part?')) return; this.boxes = []; this.save('labeled', true); },
  verdict: guard(async function (approve) {
    const t = PAGES.dataset, it = t.cur; if (!it || t.dirty || !(approve ? ['labeled', 'changes'] : ['labeled', 'approved']).includes(it.status)) return;
    let note = ''; if (!approve) { note = prompt('What needs to change?'); if (note === null) return; }
    const l = t.list(), nx = l.slice(l.findIndex(i => i.id === it.id) + 1).find(i => i.status === 'labeled');
    await api('/api/dataset/review', {json: {ids: [it.id], approve, note}}); toast(approve ? 'Approved' : 'Changes requested'); await t.after(it.id, nx?.id);
  }),
  step(n) { const l = this.list(), i = l.findIndex(v => v.id === this.cur?.id) + n; if (l[i] && this.leaveOk()) this.open(l[i]); },
  key(e) {
    if (this.tab !== 'annotate') return;
    const k = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey, cls = !mod && Object.keys(S.classes)[+e.key - 1], b = this.boxes?.[this.sel];
    const take = () => e.preventDefault();
    if (mod) {
      if (k === 'z') { take(); e.shiftKey ? this.redo() : this.undo(); } else if (k === 'y') { take(); this.redo(); }
      else if (k === 'c' && this.boxes.length) { this.clip = structuredClone(b ? [b] : this.boxes); toast(this.clip.length + ' box(es) copied'); }
      else if (k === 'v' && this.clip.length && this.img) { take(); this.push(); const w = this.img.width, h = this.img.height; this.boxes.push(...this.clip.map(c => ({cls: c.cls, box: [Math.min(c.box[0], w - 3), Math.min(c.box[1], h - 3), Math.min(c.box[2], w), Math.min(c.box[3], h)]}))); this.sel = this.boxes.length - 1; this.dirty = true; this.refresh(); }
      else if (k === 'd' && b) { take(); this.push(); this.boxes.push(this.offset(b)); this.sel = this.boxes.length - 1; this.dirty = true; this.refresh(); }
      return;
    }
    if (e.code === 'Space') { take(); this.space = true; this.cursor(); return; }
    if (e.key.startsWith('Arrow')) { if (b) { take(); const s = e.shiftKey ? 10 : 1, [x, y] = ({ArrowLeft: [-s, 0], ArrowRight: [s, 0], ArrowUp: [0, -s], ArrowDown: [0, s]})[e.key]; if (!e.repeat) this.push(); const dx = Math.max(-b.box[0], Math.min(this.img.width - b.box[2], x)), dy = Math.max(-b.box[1], Math.min(this.img.height - b.box[3], y)); b.box = [b.box[0] + dx, b.box[1] + dy, b.box[2] + dx, b.box[3] + dy]; this.dirty = true; this.refresh(); } return; }
    if (e.repeat) return;
    if (cls) this.setClass(cls);
    else if (k === 'tab' && this.boxes.length && e.target === document.body) { take(); this.sel = (this.sel + (e.shiftKey ? this.boxes.length - 1 : 1) + this.boxes.length) % this.boxes.length; this.refresh(); }
    else if (k === 'delete' || k === 'backspace') { take(); this.remove(this.sel); }
    else if (k === 'escape') { this.sel = -1; this.setTool('select'); this.refresh(); }
    else if (k === 'enter') { take(); this.save('labeled'); }
    else if (k === 'z') e.shiftKey ? this.redo() : this.undo();
    else if ({v: 1, b: 1, h: 1, c: 1}[k]) this.setTool({v: 'select', b: 'box', h: 'pan', c: 'crop'}[k]);
    else if (k === 'a' || k === 'pageup') this.step(-1); else if (k === 'd' || k === 'pagedown') this.step(1);
    else if (k === 'f') { this.fit(); this.draw(); } else if (k === '+' || k === '=') this.zoom(1.25); else if (k === '-') this.zoom(.8);
    else if (k === 'o') { this.show = !this.show; this.draw(); } else if (k === 'g' && this.cur) this.goodPart(); else if (k === 's' && this.cur) this.save('skipped');
    else if (k === 'r') this.verdict(true); else if (k === 'q') this.verdict(false); else if (k === '?') this.helpDialog();
  },
  keyup(e) { if (e.code === 'Space') { this.space = false; this.cursor(); } },

  /* ----- review gallery ----- */
  review() {
    this.rf ??= 'labeled'; const l = this.all.filter(i => i.status === this.rf);
    this.picked = new Set([...this.picked].filter(id => l.some(i => i.id === id)));
    $('#body').innerHTML = `<div class="page"><div class="pagehead"><div><h1>Review annotations</h1><p class="muted">Only approved images are used for training. Check every box before approving.</p></div><div class="seg">${['labeled', 'changes', 'approved'].map(k => `<button data-rf="${k}" class="${k === this.rf ? 'on' : ''}">${STATUS[k]} (${this.stats[k]})</button>`).join('')}</div></div>
      <div class="row" style="margin-bottom:14px"><button id="all">Select all shown</button><span class="muted" id="count"></span><span class="grow"></span><button id="bno">Request changes</button><button class="primary" id="bok">Approve selected</button></div>
      <div class="gallery">${l.slice(0, 120).map(i => `<div class="card" data-i="${i.id}" tabindex="0" role="checkbox" aria-label="Image ${i.id}"><canvas width="400" height="300"></canvas><div class="info"><span>#${i.id}, ${i.boxes.length ? i.boxes.length + ' box' + (i.boxes.length > 1 ? 'es' : '') : 'good part'}</span><button data-open="${i.id}">Open</button></div></div>`).join('')}</div>${l.length ? '' : '<p class="muted">Nothing here.</p>'}</div>`;
    const sync = () => { $('#count').textContent = `${this.picked.size} selected`; $('#bok').disabled = !this.picked.size || this.rf === 'approved'; $('#bno').disabled = !this.picked.size || this.rf === 'changes'; document.querySelectorAll('.card').forEach(c => { const on = this.picked.has(+c.dataset.i); c.classList.toggle('sel', on); c.setAttribute('aria-checked', on); }); };
    document.querySelectorAll('.card').forEach(c => {
      const it = l.find(i => i.id == c.dataset.i), cv = c.querySelector('canvas'), x = cv.getContext('2d'), im = new Image();
      im.onload = () => { const z = Math.min(400 / im.width, 300 / im.height), ox = (400 - im.width * z) / 2, oy = (300 - im.height * z) / 2; x.drawImage(im, ox, oy, im.width * z, im.height * z); x.lineWidth = 3; it.boxes.forEach(b => { x.strokeStyle = color(b.cls); const [a, d, e, f] = b.box; x.strokeRect(ox + a * z, oy + d * z, (e - a) * z, (f - d) * z); x.font = '600 16px Plex'; x.fillStyle = color(b.cls); x.fillRect(ox + a * z, Math.max(0, oy + d * z - 20), x.measureText(nice(b.cls)).width + 10, 20); x.fillStyle = '#111'; x.fillText(nice(b.cls), ox + a * z + 5, Math.max(15, oy + d * z - 5)); }); };
      im.src = '/media/dataset/' + it.file;
      const flip = () => { this.picked.has(it.id) ? this.picked.delete(it.id) : this.picked.add(it.id); sync(); };
      c.onclick = e => { if (!e.target.dataset.open) flip(); }; c.onkeydown = e => { if (e.key === ' ') { e.preventDefault(); flip(); } };
    });
    document.querySelectorAll('[data-open]').forEach(b => b.onclick = () => { this.tab = 'annotate'; this.filter = this.split = this.cls_f = ''; this.cur = {id: +b.dataset.open}; this.render(); });
    document.querySelectorAll('[data-rf]').forEach(b => b.onclick = () => { this.rf = b.dataset.rf; this.picked.clear(); this.review(); });
    $('#all').onclick = () => { l.slice(0, 120).forEach(i => this.picked.add(i.id)); sync(); };
    const act = approve => guard(async () => { let note = ''; if (!approve) { note = prompt('What needs to change?'); if (note === null) return; } const r = await api('/api/dataset/review', {json: {ids: [...this.picked], approve, note}}); toast(`${r.done} image(s) ${approve ? 'approved' : 'sent back'}`); this.picked.clear(); await this.reload(); });
    $('#bok').onclick = act(true); $('#bno').onclick = act(false); sync();
  },

  /* ----- versions ----- */
  versions: guard(async function () {
    const t = PAGES.dataset, list = await api('/api/versions'), s = t.stats; if (page !== 'dataset' || t.tab !== 'versions') return;
    const sum = Math.max(1, s.train + s.val + s.test);
    $('#body').innerHTML = `<div class="page"><div class="pagehead"><div><h1>Dataset versions</h1><p class="muted">A version freezes the approved images and labels. Later edits do not change it.</p></div></div>
    <div class="grid"><section class="panel"><h2>Approved data by split</h2><div class="splitbar">${['train', 'val', 'test'].map(k => `<i style="width:${100 * s[k] / sum}%"></i>`).join('')}</div><p>Train ${s.train}, validation ${s.val}, test ${s.test}. Defect-free images: ${s.good_parts}.</p><p class="small muted" style="margin-top:8px">New images are assigned ${t.ratio.train}/${t.ratio.val}/${t.ratio.test} from a hash of their content, so they do not move between splits. The test split is never used to train or choose a model.</p>
    <form id="mk" class="row" style="margin-top:16px"><input name="note" class="grow" placeholder="What changed in this version?" maxlength="200"><button class="primary" ${s.approved ? '' : 'disabled'}>Create version</button></form></section>
    <section class="panel"><h2>Boxes per class (approved)</h2><table><thead><tr><th>Class</th><th>Train</th><th>Validation</th><th>Test</th></tr></thead><tbody>${Object.entries(s.per_class).map(([c, v]) => `<tr><td><span class="dot" style="background:${color(c)}"></span>${nice(c)}</td><td>${v.train}</td><td>${v.val}</td><td>${v.test}</td></tr>`).join('')}</tbody></table></section>
    <section class="panel wide"><h2>Version history</h2>${list.length ? `<table><thead><tr><th>Version</th><th>Created</th><th>Note</th><th>Train</th><th>Validation</th><th>Test</th><th>Export</th></tr></thead><tbody>${list.map(v => `<tr><td><b>v${v.id}</b></td><td>${when(v.created)}</td><td>${esc(v.note || '')}</td><td>${v.counts.train}</td><td>${v.counts.val}</td><td>${v.counts.test}</td><td><a class="btn" href="/api/versions/${v.id}/export.zip">YOLO .zip</a></td></tr>`).join('')}</tbody></table>` : '<p class="muted">No versions yet. Approve images, then create the first version.</p>'}</section></div></div>`;
    $('#mk').onsubmit = guard(async e => { e.preventDefault(); const r = await api('/api/versions', {json: {note: new FormData(e.target).get('note')}}); toast(`Version v${r.id} created`); await t.versions(); });
  }),

  /* ----- dialogs ----- */
  dialog(title, body, foot = '') { $('#modal').innerHTML = `<div class="dialog" role="dialog" aria-modal="true" aria-label="${title}"><header><h2 class="grow">${title}</h2><button id="mx">Close</button></header><div class="body">${body}</div>${foot ? `<footer>${foot}</footer>` : ''}</div>`; $('#mx').onclick = () => this.closeModal(); $('#mx').focus(); },
  closeModal() { const m = $('#modal'); if (m) m.innerHTML = ''; },
  helpDialog() { this.dialog('Keyboard shortcuts', `<div class="keys">${SHORTCUTS.map(([a, b]) => `<div><span>${a}</span><b>${b}</b></div>`).join('')}</div>`); },
  cameraDialog() {
    if (S.camera === 'none') return toast('No camera signal. Check the camera connection.');
    let n = 0;
    this.dialog('Capture from camera', '<img src="/api/stream" alt="Live camera" style="width:100%;max-height:56vh;object-fit:contain;background:#0b0d0f">', `<span class="grow muted" id="shots">Source: ${esc(S.camera)}</span><button class="primary" id="shoot">Capture image</button>`);
    $('#shoot').onclick = guard(async () => { const r = await api('/api/dataset/capture', {method: 'POST'}); n += r.new ? 1 : 0; $('#shots').textContent = `${n} captured`; if (!r.new) toast('This frame is already in the dataset'); await this.reload(); });
  },
  historyDialog: guard(async function () {
    const t = PAGES.dataset, rows = await api('/api/inspections?limit=200');
    t.dialog('Import from inspection history', `<div class="row" style="margin-bottom:12px"><select id="hv"><option value="">All results</option><option value="PASS">Pass</option><option value="REWORK">Rework</option><option value="REJECT">Reject</option><option value="HOLD">On hold</option><option value="OVR">Operator overrides</option></select><button id="hall">Select all shown</button><span class="grow"></span><label><input type="checkbox" id="hp" checked> Include model boxes (unverified)</label></div><div class="picks" id="picks"></div>${rows.length ? '' : '<p class="muted">No inspections yet. Inspect parts first.</p>'}`, `<span class="grow muted" id="hn">0 selected</span><button class="primary" id="himp" disabled>Import selected</button>`);
    const chosen = new Set();
    const sync = () => { $('#hn').textContent = chosen.size + ' selected'; $('#himp').disabled = !chosen.size; };
    const fill = () => { const f = $('#hv').value, l = rows.filter(r => !f || (f === 'HOLD' ? !r.final : f === 'OVR' ? r.final && r.verdict !== 'REVIEW' && r.final !== r.verdict : r.final === f));
      $('#picks').innerHTML = l.map(r => `<label><img loading="lazy" src="/media/inspections/${encodeURIComponent(r.image)}" alt=""><div><input type="checkbox" value="${r.id}" ${chosen.has(r.id) ? 'checked' : ''}><span class="grow">Part ${r.id}</span><span class="tag t-${r.final || 'REVIEW'}">${r.final || 'HOLD'}</span></div></label>`).join('');
      $('#picks').querySelectorAll('input').forEach(c => c.onchange = () => { c.checked ? chosen.add(+c.value) : chosen.delete(+c.value); sync(); }); };
    $('#hv').onchange = () => { chosen.clear(); fill(); sync(); }; $('#hall').onclick = () => { $('#picks').querySelectorAll('input').forEach(c => { c.checked = true; chosen.add(+c.value); }); sync(); };
    $('#himp').onclick = guard(async () => { const r = await api('/api/dataset/from-history', {json: {ids: [...chosen], with_predictions: $('#hp').checked}}); t.closeModal(); toast(`${r.added} imported, ${r.skipped} already in dataset or missing`); await t.reload(); });
    fill();
  })
};
