// The board game on the table: draws the state it is given and never decides anything itself.
// new Scene(view, names) then draw(G, t, dt). G is described in table.js; t is a clock in seconds.
import * as T from './three.js';
import { mat as M, C, light, Lens, box, canvasTex, P, bake, disc, enamel } from './studio.js';
import { piece, ring, crown, bell } from './pieces.js';

export const DIMS = ['content', 'communicative', 'organisation', 'language'];
const PI = Math.PI, V = (x, y, z) => new T.Vector3(x, y, z);
const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x)), lerp = (a, b, k) => a + (b - a) * k;
const span = (t, from, dur) => clamp((t - from) / dur);
const inOut = k => k < .5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2, easeIn = k => k * k * k;
const drift = (t, s = 0) => (Math.sin(t * .9 + s * 7.1) + Math.sin(t * 1.63 + s * 3.7) * .6 + Math.sin(t * .37 + s * 1.9) * .8) / 2.4;
const blink = (t, s = 0) => { const p = (t + s * 1.7) % (3.1 + (s % 3) * .7); return p < .14 ? Math.abs(p / .07 - 1) : 1; };
const INK = { ...C, organisation: '#A85800', communicative: '#0B746E' };

// ---------- places on the table ----------
const cell = n => -1.85 + n * .96, rowZ = { content: -1.42, communicative: -.45, organisation: .52, language: 1.49 };
const PARK = 4.05, BW = 8.7, BD = 4.75, BX = .35, PW = 2.9, PH = 4.0, ES = V(-6.9, -.035, .25);
const HOME = { content: V(-2.35, 0, -3.35), communicative: V(-.75, 0, -3.35), master_teacher: V(.95, 0, -3.55), organisation: V(2.65, 0, -3.35), language: V(4.05, 0, -3.3), human_review: V(6.35, 0, -2.2) };
const READ = [V(-9.05, 0, -1.55), V(-7.75, 0, -2.75), V(-6.15, 0, -2.75), V(-4.95, 0, -1.6), V(-9.2, 0, .55), V(-4.75, 0, .3)]; // around the essay
const CHAIR = V(.95, 0, -2.72), TEACH = V(4.55, 0, -1.62), STAMP = V(-4.55, 0, -.6);

export class Scene {
  constructor(view, names, docNames) {
    this.view = view; this.still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const R = this.R = new T.WebGLRenderer({ antialias: false, powerPreference: 'high-performance' });
    this.pr = Math.min(devicePixelRatio || 1, 1.6); R.setPixelRatio(this.pr); R.shadowMap.enabled = true; R.shadowMap.type = T.PCFShadowMap; view.append(R.domElement);
    const scene = this.scene = new T.Scene(); scene.background = new T.Color('#1C110A');
    this.cam = new T.PerspectiveCamera(25, 1, 2, 60); this.lens = new Lens(); this.sun = light(R, scene).sun; this.sun.target.position.set(-.6, 0, 0);
    this.buf = new T.Vector2(); this.W = this.H = 0; this.shot = null; this.v = V(0, 0, 0);
    this.build(); this.relabel(names, docNames);
  }

  build() {
    const { scene } = this, add = (geo, m, x, y, z, cast) => { const a = new T.Mesh(geo, m); a.position.set(x, y, z); a.receiveShadow = true; a.castShadow = !!cast; scene.add(a); return a; };
    add(new T.PlaneGeometry(70, 46), M.table, 0, -.12, 0).rotation.x = -PI / 2; add(box(20.4, .07, 11.6, .03), M.linen, -1.6, -.085, .1, 1);
    const hem = new T.MeshStandardMaterial({ color: '#8C7A5C', roughness: 1 });
    for (const z of [-5.5, 5.7]) add(new T.BoxGeometry(20, .012, .035), hem, -1.6, -.045, z);
    for (const x of [-11.55, 8.35]) add(new T.BoxGeometry(.035, .012, 11.2), hem, x, -.045, .1);
    this.boardT = canvasTex(2048, Math.round(2048 * BD / BW));
    const side = new T.MeshStandardMaterial({ color: '#C9B88F', roughness: .9 }), top = new T.MeshPhysicalMaterial({ map: this.boardT, roughness: .62, clearcoat: .12, clearcoatRoughness: .5 });
    add(new T.BoxGeometry(BW, .09, BD), [side, side, top, side, side, side], BX, -.045, 0, 1);
    // the essay
    this.pageT = canvasTex(1000, 1380); this.essay = new T.Group(); scene.add(this.essay);
    const geo = new T.PlaneGeometry(PW, PH, 14, 18), p = geo.attributes.position;
    for (let i = 0; i < p.count; i++) { const x = p.getX(i) / PW * 2, y = p.getY(i) / PH * 2; p.setZ(i, .012 + .10 * Math.pow(Math.max(0, x * .6 + y * .75 - .55), 2) + .05 * Math.pow(Math.max(0, -x * .7 - y * .6 - .6), 2)); }
    geo.computeVertexNormals(); const m = new T.Mesh(geo, new T.MeshPhysicalMaterial({ map: this.pageT, roughness: .85, side: T.DoubleSide })); m.rotation.x = -PI / 2; m.castShadow = m.receiveShadow = true; this.essay.add(m);
    // pieces
    this.cast = {}; for (const id of [...DIMS, 'master_teacher', 'human_review']) { const a = this.cast[id] = piece(id); a.seed = Object.keys(this.cast).length; a.pos = HOME[id].clone(); a.goal = a.pos.clone(); a.dir = V(0, 0, 0); a.last = -9; a.hop = null; a.wait = 0; a.yaw = 0; a.pitch = 0; scene.add(a.root); }
    // band markers; the red crown lands on a band the teacher changed
    const faces = red => [0, 1, 2, 3, 4, 5, ''].map(n => canvasTex(256, 256, g => { g.fillStyle = red ? '#C8102E' : '#FFFAEC'; g.fillRect(0, 0, 256, 256); g.fillStyle = red ? '#FFFAEC' : '#2E2018'; g.font = '186px Young'; g.textAlign = 'center'; g.textBaseline = 'alphabetic'; const q = g.measureText(n); g.fillText(n, 128, 128 + (q.actualBoundingBoxAscent - q.actualBoundingBoxDescent) / 2); }));
    const plain = faces(0); this.redFaces = faces(1);
    this.rings = Object.fromEntries(DIMS.map(id => { const r = ring(C[id], plain); r.scale.setScalar(.9); r.crown = crown(); r.crown.visible = false; r.top.add(r.crown); r.x = PARK; r.to = null; r.from = PARK; r.t0 = -9; r.dur = .5; scene.add(r); return [id, r]; }));
    this.bell = bell(); this.bell.position.set(3.1, -.05, 3.0); scene.add(this.bell);
    const s = this.stamp = new T.Group(); scene.add(s); s.scale.setScalar(1.5);
    P(s, disc(.3, .1, .02), enamel(C.human_review)); P(s, disc(.26, .1, .03), M.walnut, 0, .1, 0); P(s, new T.SphereGeometry(.15, 32, 24), M.walnut, 0, .46, 0); P(s, new T.CylinderGeometry(.07, .12, .26, 32), M.walnut, 0, .3, 0); bake(s);
    // the finished files: thick cards, propped up towards the viewer
    this.docs = [0, 1, 2].map(() => { const g = new T.Group(); scene.add(g); P(g, box(1.9, .1, 1.5, .04), M.cream); P(g, box(1.5, .5, .1, .03), M.walnut, 0, -.24, -.55); bake(g); g.tex = canvasTex(720, 560); const f = new T.Mesh(new T.PlaneGeometry(1.8, 1.4), new T.MeshPhysicalMaterial({ roughness: .7, map: g.tex })); f.rotation.x = -PI / 2; f.position.y = .104; f.receiveShadow = true; g.add(f); g.visible = false; return g; });
  }

  /** Part names on the board (they follow the marking key of the essay) and the names of the files. */
  relabel(names, docNames) {
    const key = JSON.stringify([names, docNames]); if (key === this.labelKey) return; this.labelKey = key;
    this.boardT.redraw((g, w, h) => { const u = w / BW, X = x => (x - BX + BW / 2) * u, Z = z => (z + BD / 2) * u; g.fillStyle = '#F0E4C8'; g.fillRect(0, 0, w, h); for (let i = 0; i < 9000; i++) { g.fillStyle = `rgba(120,90,50,${Math.random() * .05})`; g.fillRect(Math.random() * w, Math.random() * h, 3, 1); }
      g.strokeStyle = '#2F4A3E'; g.lineWidth = 11; g.strokeRect(24, 24, w - 48, h - 48); g.lineWidth = 3; g.strokeRect(42, 42, w - 84, h - 84); g.textBaseline = 'middle';
      for (const id of DIMS) { const y = Z(rowZ[id]), name = names[id] || ''; g.fillStyle = C[id]; g.globalAlpha = .15; g.beginPath(); g.roundRect(58, y - 104, w - 116, 208, 20); g.fill(); g.globalAlpha = 1; let fs = 76; do g.font = `${fs -= 2}px Young`; while (fs > 26 && g.measureText(name).width > 318); g.textAlign = 'left'; g.fillStyle = INK[id]; g.fillText(name, 84, y + 3, 330);
        g.strokeStyle = C[id]; g.lineWidth = 9; g.beginPath(); g.moveTo(X(cell(0)), y); g.lineTo(X(cell(5)), y); g.stroke(); g.setLineDash([4, 18]); g.lineCap = 'round'; g.beginPath(); g.moveTo(X(cell(5)) + 100, y); g.lineTo(X(PARK), y); g.stroke(); g.setLineDash([]); g.textAlign = 'center';
        for (let n = 0; n <= 5; n++) { g.beginPath(); g.arc(X(cell(n)), y, .335 * u, 0, 7); g.fillStyle = '#FFFAEC'; g.fill(); g.lineWidth = 7; g.stroke(); g.fillStyle = '#2E2018'; g.font = '104px Young'; g.fillText(n, X(cell(n)), y + 6); }
        g.beginPath(); g.arc(X(PARK), y, .2 * u, 0, 7); g.lineWidth = 4; g.stroke(); }
      g.fillStyle = 'rgba(70,40,15,.16)'; g.fillRect(w / 2 - 2, 0, 3, h); });
    this.docs.forEach((d, i) => d.tex.redraw((g, w, h) => { g.fillStyle = '#FFFAEC'; g.fillRect(0, 0, w, h); g.fillStyle = [C.content, '#A85800', '#2F7D4F'][i]; g.fillRect(0, 0, w, 128); g.beginPath(); g.moveTo(600, 26); g.lineTo(634, 62); g.lineTo(682, 28); g.lineWidth = 16; g.lineCap = g.lineJoin = 'round'; g.strokeStyle = '#FFFAEC'; g.stroke();
      const words = docNames[i].split(' '); let fs = 118; do g.font = `${fs -= 2}px Young`; while (Math.max(...words.map(x => g.measureText(x).width)) > w - 90); g.fillStyle = '#2E2018'; g.textAlign = 'center'; g.textBaseline = 'middle'; words.forEach((x, k) => g.fillText(x, w / 2, 344 + (k - (words.length - 1) / 2) * fs * 1.08)); }));
  }

  /** The essay sheet: its topic, lines that only look like writing (the student's words stay private), and one mark per problem found. */
  drawPage(G, t) {
    const ok = G.stampAt != null && t > G.stampAt + 1.36, key = [G.topic, DIMS.map(d => G.found[d] || 0), ok].join('|'); if (key === this.pageKey) return; this.pageKey = key;
    this.pageT.redraw((g, w) => {
      g.fillStyle = '#FFFDF4'; g.fillRect(0, 0, w, 1380); g.fillStyle = '#2E2018'; g.textBaseline = 'alphabetic'; g.textAlign = 'left';
      let fs = 62, lines; const wrap = () => { lines = ['']; for (const word of String(G.topic || '').split(/\s+/)) { const x = lines[lines.length - 1], y = x ? x + ' ' + word : word; if (g.measureText(y).width > w - 150 && x) lines.push(word); else lines[lines.length - 1] = y; } };
      do { g.font = `${fs -= 4}px Young`; wrap(); } while (lines.length > 2 && fs > 38); if (lines.length > 2) lines = [lines[0], lines[1].replace(/.{2}$/, '…')];
      lines.forEach((x, i) => g.fillText(x, 74, 112 + i * fs * 1.12)); let y = 112 + (lines.length - 1) * fs * 1.12; g.fillStyle = '#C8102E'; g.fillRect(74, y + 24, 120, 5); y += 92;
      const words = []; let s = 7; const rnd = () => (s = s * 16807 % 2147483647) / 2147483647;
      for (const n of [4, 7, 6, 5, 4]) { for (let l = 0; l < n; l++) { let x = 74; const end = l === n - 1 ? w * .55 : w - 66; while (x < end - 40) { const ww = Math.min(26 + rnd() * 118, w - 66 - x); words.push([x, y, ww]); x += ww + 14; } y += 36; } y += 16; }
      const marks = new Map(); DIMS.forEach((d, i) => { for (let k = 0; k < Math.min(12, G.found[d] || 0); k++) { let at = (i * 7 + 5 + k * 17) % words.length; while (marks.has(at)) at = (at + 1) % words.length; marks.set(at, d); } });
      words.forEach(([x, yy, ww], i) => { const d = marks.get(i); g.fillStyle = d ? C[d] : '#B9AD9B'; g.beginPath(); if (d) g.roundRect(x - 5, yy - 24, ww + 10, 32, 7); else g.roundRect(x, yy - 14, ww, 11, 5); g.fill(); });
      if (ok) { g.strokeStyle = '#C8102E'; g.globalAlpha = .92; g.lineCap = g.lineJoin = 'round'; g.lineWidth = 20; g.beginPath(); g.ellipse(730, 1150, 150, 140, -.2, 0, 7); g.stroke(); g.lineWidth = 34; g.beginPath(); g.moveTo(655, 1155); g.lineTo(712, 1212); g.lineTo(812, 1085); g.stroke(); g.globalAlpha = 1; } });
  }

  // ---------- where everybody belongs in this state ----------
  contact(id) { return .45 + this.cast[id].r * .92; }
  place(id, G, t) {
    const f = G.floor, a = this.cast[id];
    if (G.mode === 'read' && DIMS.includes(id)) { // a reader moves on around the sheet from time to time: marking takes a while
      if (G.readers[id] === 'done') { a.spot = null; return HOME[id]; }
      if (a.spot == null) { a.spot = DIMS.indexOf(id); if (DIMS.some(d => d !== id && this.cast[d].spot === a.spot)) a.spot = [0, 1, 2, 3, 4, 5].find(i => !DIMS.some(d => this.cast[d].spot === i)); a.moveAt = t + 9 + a.seed * 3.1; }
      if (t > a.moveAt && !this.still) { const free = [0, 1, 2, 3, 4, 5].filter(i => !DIMS.some(d => this.cast[d].spot === i)).sort((p, q) => READ[p].distanceTo(a.pos) - READ[q].distanceTo(a.pos)); a.spot = free[0]; a.moveAt = t + 11 + a.seed * 2.3; }
      return READ[a.spot]; }
    a.spot = null;
    if (G.mode === 'table') {
      if (DIMS.includes(id)) { const on = f && (f.agent === id || (f.phase === 'debate' && f.to === id)); if (!on) return HOME[id]; const x = this.rings[id].x, c = this.contact(id), hides = f.agent !== id && rowZ[id] > rowZ[f.agent] && Math.abs(x + c - this.rings[f.agent].x) < .7;
        return V(x + (hides ? -c : c), 0, rowZ[id]); } // the one spoken to never stands in front of the speaker's marker
      if (id === 'master_teacher') { if (G.proposing) return V(cell([2.9, 1.2, 4.2, 2.2][Math.floor((t - G.since) / 6.5) % 4]), 0, CHAIR.z); return f?.agent === id || G.thinking === id ? CHAIR : HOME[id]; }
      if (id === 'human_review') return f?.agent === id ? TEACH : HOME[id]; }
    if (id === 'human_review' && G.mode === 'waiting') return TEACH;
    if (id === 'human_review' && G.mode === 'done') return t > G.stampAt - .1 ? STAMP : TEACH;
    return HOME[id];
  }

  /** Hop by hop towards the goal; a new goal takes over at the next landing. */
  walk(id, G, t) {
    const a = this.cast[id], goal = this.place(id, G, t), ringed = G.mode === 'table' && DIMS.includes(id) && goal !== HOME[id];
    if (G.snap || this.still) { a.pos.copy(goal); a.hop = null; a.last = t - 9; a.moving = false; a.y = a.lean = 0; return; }
    if (!a.hop) { const d = Math.hypot(goal.x - a.pos.x, goal.z - a.pos.z);
      if (ringed && d < .75 && Math.abs(goal.z - a.pos.z) < .05) a.pos.copy(goal); // in touch with the marker: slides with it
      else if (d > .04) { if (a.goalKey !== goal.x.toFixed(1) + goal.z.toFixed(1)) { a.goalKey = goal.x.toFixed(1) + goal.z.toFixed(1); a.wait = t + (G.mode === 'read' || G.mode === 'table' && !G.floor ? a.seed * .16 : .02); }
        if (t >= a.wait) { const n = Math.max(1, Math.round(d / 2.7)), to = a.pos.clone().lerp(goal, 1 / n); if (n > 1) to.z -= Math.abs(goal.x - a.pos.x) > 3 && to.z > -2.6 && a.pos.z < -1 && goal.z < -1 ? .9 : 0; a.hop = { from: a.pos.clone(), to, t0: t }; a.dir.subVectors(to, a.pos).normalize(); } } }
    if (!a.hop && G.thinking === id && t - a.last > 5 + a.seed * .4) { a.hop = { from: a.pos.clone(), to: a.pos.clone(), t0: t }; a.dir.set(0, 0, 0); } // a small hop on the spot: still busy
    a.moving = !!a.hop; a.y = a.lean = 0;
    if (a.hop) { const f = clamp((t - a.hop.t0) / (a.human ? .3 : .28)), k = inOut(clamp((f - .08) / .84)); a.pos.lerpVectors(a.hop.from, a.hop.to, k); a.y = Math.pow(Math.sin(clamp((f - .05) / .9) * PI), .85) * (a.human ? .55 : .5); a.lean = Math.cos(f * PI) * .2; if (f >= 1) { a.pos.copy(a.hop.to); a.hop = null; a.last = t; a.moving = false; a.y = a.lean = 0; } }
  }

  moveRing(id, G, t) {
    const r = this.rings[id], a = this.cast[id], want = G.bands[id] ?? null, rest = want == null ? PARK : cell(want);
    if (G.snap || this.still) { r.x = r.from = rest; r.to = want; r.t0 = -9; }
    else if (want !== r.to) { // the examiner pushes: wait until the piece stands at its marker
      const mine = G.mode === 'table' && G.floor?.agent === id, there = !a.moving && Math.abs(a.pos.x - r.x - this.contact(id)) < .1 && Math.abs(a.pos.z - rowZ[id]) < .1; r.waited ??= t;
      if (!mine || (there && t - a.last > .12) || t - r.waited > 2.2) { r.from = r.x; r.to = want; r.t0 = Math.max(t, G.red[id] || 0); r.dur = .34 + Math.abs(rest - r.x) * .12; r.waited = null; } }
    const k = inOut(span(t, r.t0, r.dur)), goal = r.to == null ? PARK : cell(r.to); r.x = lerp(r.from, goal, k); r.sliding = k > 0 && k < 1 ? Math.sign(goal - r.from) : 0;
    r.position.set(r.x, .002, rowZ[id]); const n = Math.round((r.x - cell(0)) / .96), red = G.red[id], hu = red ? span(t, red + .5, .42) : 0, face = n > 5 ? 6 : Math.max(0, n);
    if (red && t > red + .85) { r.n = 'red'; r.face.material.map = this.redFaces[face]; } else r.show(face);
    r.crown.visible = hu > 0; r.crown.position.set(0, .13 + (1 - easeIn(hu)) * 1.7, 0); r.crown.rotation.y = (1 - hu) * 2;
  }

  // ---------- eyes, heads, hands ----------
  act(id, G, t) {
    const a = this.cast[id], T0 = this.still ? 1.9 : t, on = G.say?.agent === id && !this.still ? Math.min(1, (t - G.say.start) * 3) : 0, r = this.rings[id], f = G.floor, think = G.thinking === id || (G.mode === 'read' && G.readers[id] && G.readers[id] !== 'done' && !a.moving);
    const st = T0 > a.last ? Math.exp(-(T0 - a.last) * 7) * Math.sin((T0 - a.last) * 24) * .1 : 0, push = r && r.sliding && G.mode === 'table' ? r.sliding : 0, x = a.pos.x, z = a.pos.z;
    const k0 = G.mode === 'done' && a.human && t < G.stampAt - .2 && Object.keys(G.red).length ? inOut(span(t, G.since + .2, .4)) * (1 - inOut(span(t, G.stampAt - .7, .5))) : 0; a.reach = k0;
    a.root.position.set(x, a.y + Math.abs(push) * .2 * a.r, z); const w = a.moving ? a.lean : st, rock = on * Math.sin((t - (G.say?.start || 0)) * 6.4) * .045;
    a.tilt.rotation.set(a.dir.z * w + k0 * .1, 0, -a.dir.x * w - push * .24 + rock);
    // where they look
    const L = this.v; let ty = 1.3; const cam = this.cam.position, look = o => { L.copy(o); };
    if (G.say && G.say.agent !== id) { look(this.cast[G.say.agent].pos); ty = this.cast[G.say.agent].h * .75; }
    else if (on && this.cast[G.say.to]) { look(this.cast[G.say.to].pos); ty = this.cast[G.say.to].h * .75; }
    else if (on) L.set(lerp(cam.x, x, .55), 0, cam.z);
    else if (G.mode === 'read' || (G.mode === 'done' && t > G.stampAt && t < G.stampAt + 1.9)) { look(this.essay.position); ty = 0; if (G.mode === 'read' && G.readers[id] === 'done') { L.set(cam.x, 0, cam.z); ty = 1.3; } }
    else if ((G.mode === 'waiting' && a.human) || G.proposing && id === 'master_teacher') { look(this.rings[DIMS[Math.floor(T0 / 2.6 + a.seed) % 4]].position); ty = 0; if (a.human && T0 % 13 > 10) { L.set(cam.x, 0, cam.z); ty = 3; } }
    else if (G.thinking && this.cast[G.thinking] && G.thinking !== id) { look(this.cast[G.thinking].pos); ty = 1.4; }
    else if (think && r) { look(r.position); ty = Math.sin(T0 * .5 + a.seed) > .2 ? 2.6 : 0; }
    else if (G.mode === 'waiting') look(this.cast.human_review.pos);
    else if (k0) { look(r?.position || this.rings[Object.keys(G.red)[0]].position); ty = 0; }
    else L.set(cam.x, 0, cam.z);
    let yaw = Math.atan2(L.x - x, L.z - z); const dist = Math.hypot(L.x - x, L.z - z) || 1, lim = id === 'master_teacher' ? .5 : a.human ? .42 : .72, cy = Math.atan2(cam.x - x, cam.z - z), aim = clamp(yaw, cy - lim, cy + lim); // faces stay readable for the viewer
    const s = this.still || G.snap ? 1 : 1 - Math.exp(-this.dt * 9), pitch = clamp((a.h * .75 - ty) / dist * .5, -.15, a.human ? .16 : .36); a.yaw += (aim - a.yaw) * s; a.pitch += (pitch - a.pitch) * s;
    a.root.rotation.y = a.yaw * .6; a.head.rotation.set(a.pitch + on * Math.sin(T0 * 7.3) * .04, a.yaw * .4 + drift(T0 * .5, a.seed) * .04, drift(T0 * .4, a.seed + 5) * .03 + (think ? Math.sin(T0 * 1.1 + a.seed) * .06 : 0));
    const ex = clamp((yaw - aim) * .5 + drift(T0 * .6, a.seed + 2) * .25 + (think && G.mode === 'read' ? Math.sin(T0 * 2.6 + a.seed) * .7 : 0), -1, 1), ey = clamp(-a.pitch * 1.9, -1, .4), b = this.still ? 1 : blink(T0, a.seed);
    for (const e of a.eyes) { e.position.x = ex * e.r; e.position.y = ey * e.r; if (a.human) e.scale.y = b < .5 ? .12 : 1; } for (const l of a.lids) l.visible = b < .5;
    const arguing = f?.phase === 'debate' && DIMS.includes(f.to) && (f.agent === id || f.to === id), cross = arguing ? .5 : think ? .3 : -.12, up = (on ? .02 + .012 * Math.sin(T0 * 7) : 0) + (G.mode === 'done' ? .02 : 0);
    for (const q of a.brows) { q.rotation.z = q.s * cross * .5; q.position.y = q.y0 + up - Math.max(0, cross) * .025; } if (a.mouth) a.mouth.scale.set(1 + on * .18 * Math.sin(T0 * 11), 1 + on * .35 * Math.sin(T0 * 13), 1);
    if (a.tassel) a.tassel.rotation.z = drift(T0 * 1.1, 3) * .1 + w * 1.6; if (a.horn) a.horn.scale.setScalar(1 + on * .035 * Math.abs(Math.sin(T0 * 9)));
    if (a.arms) { const [l, q] = a.arms, tk = on * (1 - k0); l.rotation.set(lerp(-.35 - tk * .5 + Math.sin(T0 * 1.9) * .03, -.75, k0), 0, lerp(-.22, -1.05, k0)); l.f.rotation.set(lerp(-.9 - tk * .35 + Math.sin(T0 * 2.6) * .08 * tk, -.35, k0), 0, lerp(.35, .1, k0)); q.rotation.set(-.3 - (G.stampAt != null ? span(t, G.stampAt + 1.35, .35) * (1 - span(t, G.stampAt + 2.2, .3)) * .3 : 0), 0, .22); q.f.rotation.set(-.8, 0, -.3); }
  }

  props(G, t) {
    const e = this.essay, k = G.mode === 'empty' ? 0 : this.still ? 1 : inOut(span(t, G.essayAt, 1.9)); e.visible = k > 0;
    e.position.set(lerp(-8.6, ES.x, k), ES.y + Math.pow(1 - k, .8) * 3.4 + Math.sin(k * PI) * .3, lerp(9, ES.z, k)); e.rotation.set(Math.sin(k * PI) * -.22, lerp(.9, .1, k), (1 - k) * .4);
    const q = t - (G.bellAt ?? -9), hit = q > 0 && q < .5 ? Math.sin(clamp(q / .16) * PI) : 0; this.bell.k.position.y = .62 - hit * .07; this.bell.b.rotation.z = q > .06 && q < 2.5 && !this.still ? Math.exp(-q * 2.2) * Math.sin(q * 38) * .035 : 0;
    const a = G.stampAt != null ? t - G.stampAt : -1, dn = easeIn(span(a, 1.06, .3)), up = inOut(span(a, 1.6, .5)), sx = ES.x + .68, sz = ES.z + 1.32, s = this.stamp; s.visible = a > .7; s.position.set(lerp(sx, sx + 1.25, up), lerp(2.4, 0, dn) + Math.sin(up * PI) * .7 - up * .05, lerp(sz, sz + .15, up));
    this.docs.forEach((d, i) => { const f = a > 0 ? 1 - Math.pow(1 - span(a, 2.3 + i * .2, .6), 3) : 0; d.visible = f > 0; d.position.set(-6.95 + i * 2.1, .48 + (1 - f) * 1.2, lerp(5.6, 4, f)); d.rotation.set(.62 - (1 - f) * .5, [.05, 0, -.05][i], 0); });
  }

  // ---------- camera: target, distance, yaw, pitch, screen x, screen y, aperture, focus point ----------
  frame(G, t) {
    const L = this.tall, f = G.floor;
    if (G.mode === 'read') return L ? [V(-7, .75, -.6), 18.5, .04, .56, 0, -.02, .5, V(-6.9, .3, .25)] : [V(-6.2, .75, -.75), 12.4, .06, .55, 0, -.04, .5, V(-6.9, .3, .25)];
    if (G.mode === 'done' && t > G.stampAt) return L ? [V(-4.95, .9, 1.6), 25, .02, .56, 0, .02, .14, V(-4.9, .5, 3)] : [V(-5, .9, 1.35), 17.2, .05, .5, .3, -.09, .1, V(-4.9, .5, 3)];
    if (G.mode === 'waiting' || G.mode === 'done' || (f?.agent === 'human_review' && G.mode === 'table')) return L ? [V(2.2, 1, -.7), 21, -.05, .54, 0, .05, .2, V(3, .8, -.6)] : [V(1.75, 1.05, -.75), 13.4, -.07, .5, .28, -.09, .24, V(3, .8, -.6)];
    if (G.mode === 'table' && f && f.phase !== 'present' && !G.proposing) {
      if (f.agent === 'master_teacher') return L ? [V(.75, 1.1, -1.6), 17, .03, .46, 0, .05, .7, V(.95, 1.2, -2.7)] : [V(.85, 1.1, -1.5), 11.2, .05, .45, G.say ? .32 : .14, -.05, .5, V(.95, 1.2, -2.4)];
      if (DIMS.includes(f.agent)) { const both = f.phase === 'debate' && DIMS.includes(f.to) ? f.to : f.agent, bx = i => cell(G.bands[i] ?? 3), x = (bx(f.agent) + bx(both)) / 2 + .5, z = (rowZ[f.agent] + rowZ[both]) / 2, wide = Math.abs(rowZ[f.agent] - rowZ[both]) * .8; return L ? [V(x, .9, z - .2), 15.6 + wide, .05, .44, 0, .05, .5, V(x, 1.1, z)] : [V(x, .95, z - .15), 10.4 + wide, .06, .43, G.say ? .33 : .12, -.02, both === f.agent ? .7 : .45, V(x, 1.1, z)]; } }
    if (G.mode === 'table' || G.mode === 'error') return L ? [V(.45, .7, -.3), 31.5, 0, .64, 0, .02, .2, V(.1, .6, rowZ[f?.agent] ?? 0)] : [V(1.35, .75, -.5), 14.4, -.05, .53, .3, -.07, .3, V(1.3, .6, rowZ[f?.agent] ?? 0)];
    return L ? [V(.5, .8, -.6), 31, 0, .6, 0, .02, .15, V(.1, .8, -1.6)] : [V(1.5, .8, -.9), 16, -.06, .47, 0, -.05, .2, V(.7, .9, -1.8)];
  }
  camera(G, t) {
    const g = this.frame(G, t), s = this.shot, asp = this.cam.aspect, k = !s || G.snap || this.still ? 1 : 1 - Math.exp(-this.dt * 3.6);
    if (!s || k === 1) this.shot = { a: g.map(x => x.clone?.() ?? x), b: g.map(x => x.clone?.() ?? x) }; else for (const [c, to] of [[s.a, g], [s.b, s.a]]) to.forEach((x, i) => { if (x.isVector3) c[i].lerp(x, k); else c[i] += (x - c[i]) * k; }); // smoothed twice: soft start, soft stop
    const [at, d0, y0, p, ox, oy, ap, fp] = this.shot.b, fit = this.tall ? Math.max(.62, .67 / asp) : Math.max(1, 1.83 / asp), T0 = this.still ? 0 : t, d = d0 * fit * (1 + Math.sin(T0 * .11) * .018), yaw = y0 + drift(T0 * .3, 2) * .03, c = this.cam;
    c.position.set(at.x + Math.sin(yaw) * Math.cos(p) * d, at.y + Math.sin(p) * d, at.z + Math.cos(yaw) * Math.cos(p) * d); c.lookAt(at); c.updateProjectionMatrix(); const e = c.projectionMatrix.elements; e[8] = -ox; e[9] = -oy; c.projectionMatrixInverse.copy(c.projectionMatrix).invert(); c.updateMatrixWorld();
    return [this.v.subVectors(fp, c.position).dot(c.getWorldDirection(V(0, 0, 0))), ap];
  }

  size() { const w = this.view.clientWidth, h = this.view.clientHeight; if (!w || !h) return false; if (w !== this.W || h !== this.H || this.resized) { this.W = w; this.H = h; this.resized = false; this.tall = w <= 700; this.shot = null; this.R.setPixelRatio(this.pr); this.R.setSize(w, h, false); this.R.getDrawingBufferSize(this.buf); this.lens.size(this.buf.x, this.buf.y); this.cam.aspect = w / h; } return true; }
  /** Slow computer: fewer pixels instead of fewer frames. */
  lighter() { if (this.pr <= .8) return; this.pr = Math.max(.8, this.pr * .8); this.resized = true; }

  draw(G, t, dt) {
    if (!this.size()) return; this.dt = dt; const T0 = this.still ? 0 : t;
    this.sun.position.set(-19 + drift(T0 * .5, 1) * .1, 20, 9.5 + drift(T0 * .45, 6) * .1);
    this.drawPage(G, t); for (const id of DIMS) this.moveRing(id, G, t); for (const id in this.cast) this.walk(id, G, t);
    const [f, ap] = this.camera(G, t); for (const id in this.cast) this.act(id, G, t); this.props(G, t); this.lens.render(this.R, this.scene, this.cam, f, ap);
  }
}
