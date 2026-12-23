// Where each step's words go, so that no two boxes of words sit on each other.
//
// Putting each step's words under its number with nothing checked gives three boxes on top of each
// other when three steps sit a row or two apart. Here every box is tried in a few places
// around its number, in order, and the first that is inside the screen and clear of everything already
// there is taken -- the boxes before it, every number, and every place a step marks (the words must not
// cover what they point at). Nothing fits: the place that covers least, and the answer says so.
//
// Pure: rectangles in, rectangles out, so it can be tested without a screen.
// Display only; nothing here clicks.
'use strict';

const GAP = 6;          // the least room between two things
const MARGIN = 8;       // the least room to the screen's edge
const SIDE = 20;        // from a number's centre to words beside it
const BELOW = 18;       // from a number's centre to words under or over it

const overlap = (a, b) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x))
  * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));
const grow = (r, g) => ({ x: r.x - g, y: r.y - g, w: r.w + 2 * g, h: r.h + 2 * g });
const inside = (r, width, height) => r.x >= MARGIN && r.y >= MARGIN
  && r.x + r.w <= width - MARGIN && r.y + r.h <= height - MARGIN;

// The places to try around one number, the first ones first: beside it on the side facing the middle of
// the screen · under · over · the other side -- then the same, one box further out each round.
function candidates(anchor, size, width) {
  const { w, h } = size;
  const toMiddle = anchor.x < width / 2 ? 1 : -1;
  const sideX = (s) => (s > 0 ? anchor.x + SIDE : anchor.x - SIDE - w);
  const step = h + GAP;
  // Beside: level with the number first, then a box lower, a box higher, two lower.
  const shifts = [0, step, -step, 2 * step];
  const out = [];
  for (let k = 0; k < shifts.length; k++) {
    out.push({ x: sideX(toMiddle), y: anchor.y - h / 2 + shifts[k] });
    out.push({ x: anchor.x - w / 2, y: anchor.y + BELOW + k * step });
    out.push({ x: anchor.x - w / 2, y: anchor.y - BELOW - h - k * step });
    out.push({ x: sideX(-toMiddle), y: anchor.y - h / 2 + shifts[k] });
  }
  return out.map((c) => ({ x: Math.round(c.x), y: Math.round(c.y), w, h }));
}

// Held inside the screen: a box that would leave it is slid back in, then judged like any other.
function clamp(r, width, height) {
  return { ...r, x: Math.min(Math.max(r.x, MARGIN), width - MARGIN - r.w),
    y: Math.min(Math.max(r.y, MARGIN), height - MARGIN - r.h) };
}

// steps: [{ anchor: {x, y, r}, mark: {x, y, w, h}, size: {w, h} }] in the order they are numbered.
// Returns [{ x, y, w, h, clear }] -- clear is false only when nothing fitted and the least bad was taken.
function place(steps, { width, height } = {}) {
  const fixed = [];                          // what no words may cover: every number and every marked place
  for (const s of steps) {
    const r = (s.anchor.r || 12) + 2;
    fixed.push({ x: s.anchor.x - r, y: s.anchor.y - r, w: 2 * r, h: 2 * r });
    if (s.mark) fixed.push(s.mark);
  }
  const placed = [];
  for (const s of steps) {
    let best = null;
    for (const raw of candidates(s.anchor, s.size, width)) {
      const c = inside(raw, width, height) ? raw : clamp(raw, width, height);
      const covered = fixed.reduce((n, f) => n + overlap(grow(c, GAP / 2), f), 0)
        + placed.reduce((n, p) => n + overlap(grow(c, GAP), p), 0);
      // Far from its own number is worse, a little: between two clear places the nearer wins.
      const far = Math.hypot(c.x + c.w / 2 - s.anchor.x, c.y + c.h / 2 - s.anchor.y);
      const score = covered * 1000 + far;
      if (!best || score < best.score) best = { ...c, score, covered };
      if (covered === 0) break;              // the first clear place, in the order above
    }
    placed.push({ x: best.x, y: best.y, w: best.w, h: best.h, clear: best.covered === 0 });
  }
  return placed;
}

// Every pair of boxes that meet, and every box that covers a number or a marked place -- what the tests
// count. Empty is the only good answer.
function clashes(steps, boxes) {
  const found = [];
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) if (overlap(boxes[i], boxes[j]) > 0) found.push(['words', i, j]);
    steps.forEach((s, j) => {
      const r = (s.anchor.r || 12);
      if (overlap(boxes[i], { x: s.anchor.x - r, y: s.anchor.y - r, w: 2 * r, h: 2 * r }) > 0) found.push(['number', i, j]);
      if (s.mark && overlap(boxes[i], s.mark) > 0) found.push(['mark', i, j]);
    });
  }
  return found;
}

const api = { place, clashes, overlap, GAP, MARGIN };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
else window.EyePlace = api;
