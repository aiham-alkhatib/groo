// Draws the eye's marks, one of three ways: numbered steps by default, or the ball or the light as
// choices in the bubble's settings. In the steps a box is its
// edges, a point a ring round it; each has a red number, a dashed thread runs from one number to the next,
// and its words sit where eye-place.js finds room -- never on each other, on a number, or on what they
// mark. One mark is number 1 alone, with no thread. Display only; the window lets every press through.
'use strict';

const NS = 'http://www.w3.org/2000/svg';
const ov = document.getElementById('ov');
const words = document.getElementById('words');
const lang = new URLSearchParams(location.search).get('lang') || 'en';
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
// Arabic-Indic digits for an Arabic panel: 0x0660 + the digit.
const num = (n) => (lang === 'ar' ? String(n).replace(/\d/g, (d) => String.fromCharCode(0x0660 + Number(d))) : String(n));
const RING = 14;          // a point's ring
const BADGE = 12;         // a number's circle

function node(tag, attrs, parent = ov) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  parent.appendChild(el);
  return el;
}
const circ = (cx, cy, r) => `M${cx - r} ${cy} a${r} ${r} 0 1 0 ${2 * r} 0 a${r} ${r} 0 1 0 ${-2 * r} 0`;
const rrect = (r, k) => `M${r.x + k} ${r.y} H${r.x + r.w - k} Q${r.x + r.w} ${r.y} ${r.x + r.w} ${r.y + k} V${r.y + r.h - k} `
  + `Q${r.x + r.w} ${r.y + r.h} ${r.x + r.w - k} ${r.y + r.h} H${r.x + k} Q${r.x} ${r.y + r.h} ${r.x} ${r.y + r.h - k} V${r.y + k} `
  + `Q${r.x} ${r.y} ${r.x + k} ${r.y} Z`;

function drawOn(g, at) {
  if (still) return;
  for (const p of g.querySelectorAll('path')) {
    const len = p.getTotalLength();
    p.style.strokeDasharray = `${len} ${len}`;
    p.animate([{ strokeDashoffset: len }, { strokeDashoffset: 0 }],
      { duration: Math.min(420, 160 + len * 0.9), delay: at, easing: 'cubic-bezier(.3,.6,.2,1)', fill: 'both' });
  }
}
function fade(el, at) {
  if (!still) el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 240, delay: at, easing: 'ease-out', fill: 'both' });
}
function pop(el, at) {
  if (still) return;
  el.style.transformBox = 'fill-box';
  el.style.transformOrigin = 'center';
  el.animate([{ opacity: 0, transform: 'scale(.6)' }, { opacity: 1, transform: 'scale(1)' }],
    { duration: 260, delay: at, easing: 'cubic-bezier(.2,.9,.3,1.2)', fill: 'both' });
}
function stroke(d, { w = 1.5, dash, at = 0 } = {}) {
  const g = node('g', {});
  const common = { d, fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', ...(dash ? { 'stroke-dasharray': dash } : {}) };
  node('path', { ...common, stroke: 'rgba(8,10,14,.55)', 'stroke-width': w + 2.6 }, g);
  node('path', { ...common, stroke: 'var(--mark)', 'stroke-width': w }, g);
  if (dash) fade(g, at); else drawOn(g, at);
}
function badge(x, y, n, at) {
  const g = node('g', {});
  node('path', { d: circ(x, y, BADGE), fill: 'var(--mark)', stroke: 'rgba(8,10,14,.6)', 'stroke-width': 1.2 }, g);
  const t = node('text', { x, y: y + 1, fill: '#0b0d11', 'font-size': 13, 'font-weight': 500, 'text-anchor': 'middle',
    'dominant-baseline': 'central', 'font-family': 'Plex, system-ui' }, g);
  t.textContent = num(n);
  pop(g, at);
}

function clear() {
  ov.replaceChildren();
  words.replaceChildren();
}

// 1 · numbered steps (the default): a number at each place, a dashed thread from one to the next.
function drawSteps(spots, at) {
  for (const s of spots) s.b = s.type === 'box' ? { x: s.r.x + s.r.w - 16, y: s.r.y + 16 } : { x: s.x, y: s.r.y + s.r.h + 20 };
  for (let i = 1; i < spots.length; i++) {
    const a = spots[i - 1].b, b = spots[i].b;
    stroke(`M${a.x} ${a.y} Q${(a.x + b.x) / 2} ${Math.max(a.y, b.y) + 40} ${b.x} ${b.y}`, { dash: '3 5', w: 1.3, at: at(i) - 120 });
  }
  for (const s of spots) {
    if (s.type === 'box') stroke(rrect(s.r, 4), { at: at(s.i), w: 1.5 });
    else stroke(circ(s.x, s.y, RING), { at: at(s.i), w: 1.6 });
    badge(s.b.x, s.b.y, s.n, at(s.i) + 80);
  }
  return spots.map((s) => ({ ...s.b, r: BADGE }));
}

// 2 · the ball: the eye's ball comes to sit beside the place, and a ring goes out once.
function drawBall(spots, at, width, height) {
  const defs = node('defs', {});
  const gr = node('radialGradient', { id: 'ball', cx: '38%', cy: '34%', r: '70%' }, defs);
  node('stop', { offset: '0%', 'stop-color': '#ffffff', 'stop-opacity': '.85' }, gr);
  node('stop', { offset: '28%', 'stop-color': '#ef6b5d' }, gr);
  node('stop', { offset: '100%', 'stop-color': '#ef6b5d', 'stop-opacity': '.72' }, gr);
  return spots.map((s) => {
    const sx = s.x + s.w / 2 < width / 2 ? 1 : -1, sy = s.y + s.h / 2 < height / 2 ? 1 : -1;
    // A point: the ball beside it. A box: the box drawn, the ball at its corner toward the middle.
    const target = s.type === 'box' ? { x: sx > 0 ? s.r.x + s.r.w : s.r.x, y: sy > 0 ? s.r.y + s.r.h : s.r.y } : { x: s.x, y: s.y };
    const bp = s.type === 'box' ? { x: target.x + sx * 22, y: target.y + sy * 20 } : { x: s.x + sx * 34, y: s.y + sy * 30 };
    const t = at(s.i);
    if (s.type === 'box') {
      node('path', { d: rrect(s.r, 8), fill: 'var(--mark)', 'fill-opacity': 0.07 });
      stroke(rrect(s.r, 8), { w: 2, at: t });
    }
    stroke(`M${bp.x} ${bp.y} L${target.x} ${target.y}`, { w: 1.3, at: t + 120 });
    const g = node('g', {});
    node('path', { d: circ(bp.x, bp.y, 11), fill: 'url(#ball)', stroke: 'rgba(8,10,14,.6)', 'stroke-width': 1.2 }, g);
    if (!still) g.animate([{ translate: `${-sx * 40}px -26px`, opacity: 0 }, { translate: '0 0', opacity: 1 }],
      { duration: 380, delay: t, easing: 'cubic-bezier(.2,.8,.2,1)', fill: 'both' });
    if (!still) {
      const ring = node('circle', { cx: target.x, cy: target.y, r: 4, fill: 'none', stroke: 'var(--mark)', 'stroke-width': 1.5 });
      ring.animate([{ r: 4, opacity: 1 }, { r: 20, opacity: 0 }], { duration: 700, delay: t + 320, easing: 'ease-out', fill: 'both' });
    }
    const dot = node('path', { d: circ(target.x, target.y, 2.6), fill: 'var(--mark)', stroke: 'rgba(8,10,14,.6)', 'stroke-width': 1.2 });
    pop(dot, t + 300);
    return { ...bp, r: 11 };
  });
}

// 3 · the light: the screen dims a little, each place stays lit.
function drawLight(spots, at, width, height) {
  const holes = spots.map((s) => (s.type === 'box' ? { x: s.r.x - 1, y: s.r.y - 1, w: s.r.w + 2, h: s.r.h + 2 }
    : { x: s.x - 22, y: s.y - 22, w: 44, h: 44 }));
  const mask = node('path', { d: `M0 0 H${width} V${height} H0 Z ` + holes.map((r) => rrect(r, 6)).join(' '),
    fill: 'rgba(4,6,9,.5)', 'fill-rule': 'evenodd' });
  fade(mask, 0);
  holes.forEach((r, i) => stroke(rrect(r, 6), { at: 160 + at(i) / 3, w: 1.6 }));
  spots.forEach((s, i) => { s.r = holes[i]; });
  return holes.map((r) => ({ x: r.x + r.w / 2, y: r.y + r.h + 4, r: 2 }));
}

function draw({ marks, width, height, style }) {
  clear();
  const at = (i) => i * 360;
  // Each mark and the place it takes: a box's edges, a point's ring.
  const spots = marks.map((m, i) => {
    const r = m.type === 'box' ? { x: m.x - 5, y: m.y - 5, w: m.w + 10, h: m.h + 10 }
      : { x: m.x - RING, y: m.y - RING, w: 2 * RING, h: 2 * RING };
    return { ...m, r, i };
  });
  // Where each one's words start from -- its number, its ball, or under its light.
  const anchors = style === 'ball' ? drawBall(spots, at, width, height)
    : style === 'light' ? drawLight(spots, at, width, height) : drawSteps(spots, at);
  // The words last: measured, then placed so that none sit on each other.
  const chips = spots.map((s) => {
    const el = document.createElement('div');
    el.className = 'chip';
    el.dir = 'auto';
    el.textContent = s.label;
    if (!s.label) el.hidden = true;
    words.appendChild(el);
    return el;
  });
  const steps = spots.map((s, i) => ({ anchor: anchors[i], mark: s.r,
    size: chips[i].hidden ? { w: 0, h: 0 } : { w: chips[i].offsetWidth, h: chips[i].offsetHeight } }));
  const boxes = window.EyePlace.place(steps, { width, height });
  boxes.forEach((b, i) => {
    if (chips[i].hidden) return;
    chips[i].style.left = `${b.x}px`;
    chips[i].style.top = `${b.y}px`;
    if (!still) chips[i].animate([{ opacity: 0, translate: '0 4px' }, { opacity: 1, translate: '0 0' }],
      { duration: 220, delay: at(i) + 200, easing: 'cubic-bezier(.2,.7,.2,1)', fill: 'both' });
  });
  // For the probe: whether any two boxes of words meet (numbers only).
  window.__marks = { n: spots.length, style: style === 'ball' || style === 'light' ? style : 'steps', clashes: window.EyePlace.clashes(steps.filter((_s, i) => !chips[i].hidden),
    boxes.filter((_b, i) => !chips[i].hidden)).length };
}

window.marks.onDraw(draw);
window.marks.onClear(clear);
