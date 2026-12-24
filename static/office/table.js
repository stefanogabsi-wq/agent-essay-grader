// The director of the board game: turns the messages of /ws/office into one calm scene.
// - Every essay being marked is followed here; the table shows one of them at a time.
// - Messages for that essay wait in a queue, so each spoken line stays long enough to be read.
// - The words on top are normal HTML and work without 3D graphics; scene.js draws the table from G.
const DIMS = ['content', 'communicative', 'organisation', 'language'], BUSY = ['queued', 'running', 'resuming'];
const INK = { content: '#2B5FCB', communicative: '#0B746E', organisation: '#A85800', language: '#8E3FA8', master_teacher: '#5E45B0', human_review: '#C8102E' };
const _t = I18N.t, now = () => performance.now() / 1000 + 100; // +100: "long ago" is never negative
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const short = l => { l = String(l || '').trim(); return l.length <= 14 ? l : l.split(/\s+/)[0].slice(0, 14); };
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;

/** Long answers are cut at sentence ends into cards that can be read at a glance. */
export function pages(text, max = 180) {
  const out = []; for (const s of String(text || '').replace(/\s+/g, ' ').trim().split(/(?<=[.!?…]["”»’')]?)\s+(?=["“«‘'(\[]?[\p{Lu}\d])/u)) {
    let rest = s; if (out.length && (out[out.length - 1] + ' ' + rest).length <= max) { out[out.length - 1] += ' ' + rest; continue; }
    while (rest.length > max) { let i = rest.lastIndexOf(', ', max); if (i < max * .5) i = rest.lastIndexOf(' ', max); if (i <= 0) i = max; out.push(rest.slice(0, i + 1).trim()); rest = rest.slice(i + 1).trim(); }
    if (rest) out.push(rest); }
  return out;
}

export class Table {
  /** room: the element; open(run_id): show an essay; grade(x): a grade as text; labels(): part names of the active key */
  constructor(room, { open, grade, labels }) {
    Object.assign(this, { room, open, grade, labels }); this.runs = new Map(); this.queue = []; this.focus = null; this.scene = null; this.t = now();
    this.G = { mode: 'empty', since: this.t, readers: {}, found: {}, bands: {}, red: {}, floor: null, say: null, thinking: null, proposing: false, topic: '', essayAt: 0, stampAt: null, bellAt: null, snap: true };
    room.innerHTML = `<div class="tv"></div><div class="shade"></div><div class="cap"><b></b><span></span></div><div class="strip" hidden></div><div class="tagp" hidden></div><div class="card" hidden></div>`;
    [this.view, , this.cap, this.strip, this.tag, this.card] = room.children; this.tag.textContent = _t('office.scene.proposed');
    this.card.addEventListener('click', e => { if (e.target.closest('button')) this.open(this.focus); });
    this.last = 0; this.slow = [0, 0];
    if (still) setInterval(() => this.frame(), 250); else { const loop = () => { this.frame(); requestAnimationFrame(loop); }; requestAnimationFrame(loop); }
    // the 3D table is heavy to prepare: only when it is on screen, and after the page itself is ready
    new IntersectionObserver((e, o) => { if (e[e.length - 1].isIntersecting) { o.disconnect(); (window.requestIdleCallback || setTimeout)(() => this.load()); } }).observe(room);
  }
  names() { const l = this.runs.get(this.focus)?.key?.labels || this.labels(); return Object.fromEntries(DIMS.map(d => [d, short(l[d])])); }
  name(id) { return this.names()[id] || _t('agents.' + id); }
  docNames() { return [_t('office.notes'), _t('office.report'), _t('agents.excel_writer')]; }
  async load() {
    try { await Promise.all(['20px Young', '500 20px Aleg', '700 20px Aleg'].map(f => document.fonts.load(f, 'Aä')));
      const { Scene } = await import('./scene.js'); this.scene = new Scene(this.view, this.names(), this.docNames()); this.resync(); this.room.classList.add('ready');
    } catch (e) { console.warn('The 3D table cannot be shown on this computer:', e); this.scene = null; this.room.classList.add('flat'); }
  }

  // ---------- what is true, per essay ----------
  run(r) { let x = this.runs.get(r.run_id); if (!x) this.runs.set(r.run_id, x = { readers: {}, found: {}, bands: {}, phase: 'read', working: null }); Object.assign(x, r);
    if (r.pending?.scores) x.offer = r.pending.scores; if (r.proposed) x.offer = r.proposed;
    if (['waiting', 'done', 'error'].includes(r.status)) { x.phase = r.status; x.working = null; } else if (x.phase === 'error') x.phase = Object.keys(x.bands).length ? 'table' : 'read'; return x; }
  snapshot(m) {
    this.runs.clear(); m.runs.forEach(r => this.run(r)); for (const [id, b] of Object.entries(m.tables || {})) if (this.runs.has(id)) this.runs.get(id).bands = { ...b };
    for (const a of m.agents) if (BUSY.includes(this.runs.get(a.run_id)?.status)) this.fact(a);
    for (const r of this.runs.values()) if (BUSY.includes(r.status) && Object.keys(r.bands).length) r.phase = 'table';
    this.waitingRun = m.agents.find(a => a.agent === 'human_review')?.run_id; this.focus = null; this.queue = []; this.choose(true); }
  fact(m) { const r = this.runs.get(m.run_id); if (!r) return; const id = m.agent;
    if (id === 'human_review') { if (m.state === 'waiting') this.waitingRun = m.run_id; return; }
    if (DIMS.includes(id) && r.phase === 'read') { if (m.state === 'working') r.readers[id] = 'reading'; else if (m.state === 'done') { r.readers[id] = 'done'; if (m.payload?.found != null) r.found[id] = m.payload.found; } }
    if (id === 'roundtable' && m.state === 'working') { r.phase = 'table'; if (m.run_id === this.focus && this.G.mode === 'read') this.queue.push({ kind: 'table' }); }
    if (m.state === 'working' && id !== 'roundtable') r.working = { agent: id, task: m.task, table: m.where === 'table' }; else if (r.working?.agent === id) r.working = null; }
  message(m) {
    if (m.type === 'snapshot') return this.snapshot(m);
    if (m.type === 'run') { const old = this.runs.get(m.run.run_id)?.status, r = this.run(m.run); if (r.run_id === this.focus && old !== r.status && ['waiting', 'done', 'error'].includes(r.status)) this.queue.push({ kind: r.status }); }
    else if (m.type === 'agent') this.fact(m);
    else if (m.type === 'say') { const r = this.runs.get(m.run_id); if (!r) return; r.phase = 'table'; r.working = null; if (m.score != null) r.bands[m.agent] = m.score; if (m.run_id === this.focus) this.queue.push({ kind: 'say', m }); }
    else if (m.type === 'deleted') { this.runs.delete(m.run_id); if (m.run_id === this.focus) { this.focus = null; this.queue = []; this.G.say = null; this.choose(true); } }
  }

  // ---------- which essay is on the table ----------
  choose(first) {
    const cur = this.runs.get(this.focus), t = this.t, G = this.G; if (cur && (BUSY.includes(cur.status) || this.queue.length || G.say)) return;
    const busy = [...this.runs.values()].filter(r => BUSY.includes(r.status)), rest = t - G.since > (G.mode === 'done' ? 12 : 9);
    if (cur && !rest) return; const next = busy[0] || (!cur || G.mode === 'done' ? [this.runs.get(this.waitingRun), ...this.runs.values()].find(r => r?.status === 'waiting') : null);
    if (next && next !== cur) this.show(next.run_id); else if (!cur && (first || this.G.mode !== 'empty')) this.show(null);
  }
  show(id) {
    const G = this.G, r = this.runs.get(id), t = this.t; this.focus = id; this.queue = []; Object.assign(G, { say: null, floor: null, thinking: null, proposing: false, red: {}, stampAt: null, bellAt: null, since: t, essayAt: t });
    this.scene?.relabel(this.names(), this.docNames()); if (!r) { Object.assign(G, { mode: 'empty', bands: {}, readers: {}, found: {}, topic: '' }); return; }
    G.topic = r.topic; G.readers = r.readers; G.found = r.found; const fresh = r.phase === 'read' && !Object.values(r.readers).includes('done');
    if (r.phase === 'read' || r.phase === 'table') { G.mode = r.phase; G.bands = r.phase === 'read' ? {} : { ...r.bands }; } else { G.bands = { ...r.bands }; this.step({ kind: r.phase }); if (G.stampAt != null) { G.stampAt = t - 60; for (const d in G.red) G.red[d] = t - 60; } }
    if (!fresh) { G.essayAt = t - 60; G.snap = true; }
  }
  /** After the page was hidden or folded: forget what was missed and show how it stands now. */
  resync() { if (this.focus) this.show(this.focus); else this.G.snap = true; }

  // ---------- one step of the story ----------
  step({ kind, m }) {
    const G = this.G, t = this.t, r = this.runs.get(this.focus), mode = x => { G.mode = x; G.since = t; G.floor = null; };
    if (kind === 'table') mode('table');
    else if (kind === 'say') { if (G.mode !== 'table') mode('table'); G.floor = { agent: m.agent, to: m.to, phase: m.phase }; G.red = {}; G.stampAt = null; if (m.score != null) { G.bands = { ...G.bands, [m.agent]: m.score }; } if (m.phase === 'chair') G.bellAt = t + .5;
      const p = pages(m.phase === 'present' ? I18N.server(m.text) : m.text, this.room.clientWidth <= 700 ? 130 : 180); G.say = { agent: m.agent, to: m.to, phase: m.phase, pages: p.length ? p : ['…'], i: 0, start: t }; }
    else if (kind === 'waiting') { mode('waiting'); G.bands = { ...G.bands, ...r?.offer }; }
    else if (kind === 'done') { const fin = r?.decision?.final || G.bands, ch = DIMS.filter(d => r?.offer && r.offer[d] !== fin[d]); mode('done'); G.red = Object.fromEntries(ch.map((d, i) => [d, t + .7 + i * .7])); G.bands = { ...fin }; G.stampAt = t + (ch.length ? 2.1 + ch.length * .7 : .5); }
    else if (kind === 'error') mode('error');
  }
  tick() {
    const G = this.G, t = this.t, s = G.say, q = this.queue.length;
    if (s) { const len = s.pages[s.i].length, read = Math.min(9, 2 + len * .05) + (s.i ? 0 : .8), least = q > 5 ? 2.4 : s.phase === 'present' ? 4.2 : 3.6;
      if (q ? t - s.start > Math.min(read, least) : t - s.start > read) { if (!q && s.i < s.pages.length - 1) { s.i++; s.start = t; } else G.say = null; } }
    if (!G.say && this.queue.length) this.step(this.queue.shift());
    const w = this.runs.get(this.focus)?.working, idle = !G.say && !this.queue.length && G.mode === 'table';
    G.thinking = idle && w && (DIMS.includes(w.agent) || w.agent === 'master_teacher') ? w.agent : null;
    if (G.thinking && !(w.agent === 'master_teacher' && !w.table) && (G.floor?.agent !== G.thinking || G.floor.phase !== 'think')) { G.floor = { agent: G.thinking, to: null, phase: 'think' }; } // the one who thinks steps to the marker
    const prop = idle && w?.agent === 'master_teacher' && !w.table; if (prop && !G.proposing) { G.since = t; G.floor = null; } G.proposing = prop; this.choose();
  }

  frame() {
    const t = now(), gap = t - this.last; if (document.hidden) return; this.t = t; if (this.last && gap > 4) this.resync(); this.last = t; this.tick(); this.words();
    if (!this.scene) return; const calm = this.G.mode !== 'read' && this.G.mode !== 'table' && t - this.G.since > 14; if (calm && !still && (this.skip = !this.skip)) return; // half the frames while nothing happens
    this.scene.draw(this.G, t, Math.min(.05, calm ? gap * 2 : gap)); this.G.snap = false;
    if (!calm && gap < .5) { this.slow[0] += gap; if (++this.slow[1] === 90) { if (this.slow[0] / 90 > 1 / 40) this.scene.lighter(); this.slow = [0, 0]; } }
  }

  // ---------- the words ----------
  put(el, html) { if (el._h !== html) { el._h = html; el.innerHTML = html; return true; } }
  words() {
    const G = this.G, r = this.runs.get(this.focus), n = this.names(), w = r?.working, phase = G.floor?.phase;
    const title = G.mode === 'error' ? _t('common.stopped') : _t('office.scene.' + (G.mode === 'table' ? (!G.floor && w && !w.table ? 'propose' : phase === 'feedback' ? 'feedback' : phase === 'chair' || phase === 'debate' || phase === 'think' ? 'debate' : 'table') : G.mode === 'waiting' && r?.status !== 'waiting' ? 'saving' : G.mode));
    const left = DIMS.filter(d => G.readers[d] !== 'done').length, more = [...this.runs.values()].filter(x => x !== r && BUSY.includes(x.status)).length;
    const note = G.mode === 'empty' ? _t('office.scene.emptyHint') : G.mode === 'read' ? (left && Object.keys(G.readers).length ? _t('office.scene.reading', { n: left }) : '') : G.thinking ? _t('office.scene.thinking', { name: this.name(G.thinking) }) : w && !w.table && !G.say && !DIMS.includes(w.agent) ? `${this.name(w.agent)}: ${I18N.server(w.task)}` : '';
    this.put(this.cap.firstChild, esc(title)); this.put(this.cap.lastChild, [r ? esc(r.student_id) : '', note && `<i class="${G.thinking || (G.mode === 'read' && left) ? 'live' : ''}">${esc(note)}</i>`, more ? `<i class="more">${esc(_t('office.scene.more', { n: more }))}</i>` : ''].filter(Boolean).map(x => `<span>${x}</span>`).join(''));
    // the number on top changes when the marker on the table arrives
    const late = d => (G.say?.agent === d && this.t - G.say.start < 1.5 && !G.say.i) || (G.red[d] && this.t < G.red[d] + .8);
    const band = this.shown = Object.fromEntries(DIMS.map(d => [d, late(d) ? this.shown?.[d] : G.bands[d]])), shown = Object.keys(G.bands).length > 0; this.strip.hidden = !shown;
    if (shown) { const eq = r?.key?.equal_weights !== false, all = DIMS.every(d => band[d] != null); this.put(this.strip, DIMS.map(d => `<div class="chip${G.red[d] && this.t > G.red[d] + .8 ? ' teacher' : ''}" style="--c:${INK[d]}"><i><u>${esc(n[d])}</u><s>${esc(n[d].length > 8 ? n[d].slice(0, 5) + '.' : n[d])}</s></i><strong>${band[d] ?? '–'}</strong></div>`).join('') + (eq ? `<div class="chip tot"><i>${esc(_t('office.scene.total'))}</i><strong>${all ? DIMS.reduce((a, d) => a + +band[d], 0) : '–'}</strong></div>` : '')); }
    this.tag.hidden = !(G.mode === 'waiting' && r?.status === 'waiting');
    const s = G.say, p = r?.pending, d = r?.decision; let c = '#C8102E', head = '', body = '', key = '';
    if (s) { c = INK[s.agent] || c; head = this.name(s.agent) + (s.to && s.to !== s.agent ? `<small>${esc(_t('office.scene.to', { name: this.name(s.to) }))}</small>` : ''); key = s.agent + s.start; const x = s.pages[s.i];
      body = `<p class="${x.length > 95 ? 'long' : ''}">${esc(x).replace(/“[^”]+”|«[^»]+»|&quot;.+?&quot;|(?<![\p{L}\d])&#39;[^&]+?&#39;(?!\p{L})/gu, q => `<mark>${q}</mark>`)}</p>${s.pages.length > 1 && (s.i || !this.queue.length) ? `<em>${s.i + 1}/${s.pages.length}</em>` : ''}`; }
    else if (G.mode === 'waiting' && r?.status === 'waiting' && p) { const x = p.proposal || {}; key = 'w'; head = esc(_t('office.scene.decide')); body = `<p>${esc(_t('office.scene.grade', { grade: this.grade(x['Grade (1-6)']) }))}</p><button>${esc(_t('office.scene.look'))}</button>`; }
    else if (G.mode === 'done' && this.t > G.stampAt + 1.4) { key = 'd'; head = esc(_t('office.scene.approved')); body = `<p>${d?.final_grade != null ? esc(_t('office.scene.grade', { grade: this.grade(d.final_grade) })) : ''}</p><button class="quiet">${esc(_t('office.scene.open'))}</button>`; }
    else if (G.mode === 'error') { key = 'e'; head = esc(_t('common.stopped')); body = `<p class="long">${esc(I18N.server(r?.error || ''))}</p><button class="quiet">${esc(_t('office.scene.open'))}</button>`; }
    this.card.hidden = !key; this.card.classList.toggle('small', key === 'w' || key === 'd'); if (key) { this.card.style.setProperty('--c', c); this.put(this.card, `<div><b>${head}</b>${body}</div>`); if (this.cardKey !== key) { this.card.classList.remove('in'); void this.card.offsetWidth; this.card.classList.add('in'); } } this.cardKey = key;
  }
}
