// The drag that chooses a part of the screen (eye-region.js). Press, drag, let go: that rectangle. Escape or
// a right press: nothing.
'use strict';

const dim = document.getElementById('dim');
const edge = document.getElementById('edge');
const size = document.getElementById('size');
const hint = document.getElementById('hint');
let from = null;
let rect = null;

function paint() {
  const W = innerWidth, H = innerHeight;
  const whole = `M0 0 H${W} V${H} H0 Z`;
  if (!rect) { dim.setAttribute('d', whole); edge.hidden = true; size.hidden = true; return; }
  dim.setAttribute('d', `${whole} M${rect.x} ${rect.y} h${rect.w} v${rect.h} h${-rect.w} Z`);
  for (const [k, v] of Object.entries({ x: rect.x, y: rect.y, width: rect.w, height: rect.h })) edge.setAttribute(k, v);
  edge.hidden = false;
  size.textContent = `${Math.round(rect.w)} × ${Math.round(rect.h)}`;
  size.hidden = false;
  // Under the rectangle's corner, or over it when there is no room below.
  const below = rect.y + rect.h + 30 < H;
  size.style.left = `${Math.min(rect.x, W - 90)}px`;
  size.style.top = `${below ? rect.y + rect.h + 8 : Math.max(4, rect.y - 26)}px`;
}

addEventListener('mousedown', (e) => {
  if (e.button !== 0) { window.region.done(null); return; }
  from = { x: e.clientX, y: e.clientY };
  rect = { x: from.x, y: from.y, w: 0, h: 0 };
  hint.hidden = true;
  paint();
});
addEventListener('mousemove', (e) => {
  if (!from) return;
  rect = { x: Math.min(from.x, e.clientX), y: Math.min(from.y, e.clientY),
    w: Math.abs(e.clientX - from.x), h: Math.abs(e.clientY - from.y) };
  paint();
});
addEventListener('mouseup', (e) => {
  if (!from || e.button !== 0) return;
  from = null;
  window.region.done(rect);
});
addEventListener('keydown', (e) => { if (e.key === 'Escape') window.region.done(null); });
addEventListener('contextmenu', (e) => { e.preventDefault(); window.region.done(null); });
addEventListener('resize', paint);

window.region.onWords((w) => { hint.textContent = w.hint || ''; hint.hidden = !w.hint; });
paint();
