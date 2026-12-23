// The ball: the panel's own glass ball (ui/glass.js), alone in a window a little larger than it, so it
// can bounce. A press opens the bubble, a right press opens the picker, a drag moves the window. A
// press that moved more than a few pixels was a drag, not a press.
//
// A classic script, not a module: the page loads the ball with import() (eye-scheme.js answers it).
// The window's corners are not the ball: the mouse goes through them to the program underneath, and
// only over the ball does the window take it (eye.js `eye:solid`).
const host = document.getElementById('ball');
// The ball's width in the window, and the window's -- eye.js sends both (BALL_D, BALL).
let D = 52;
let glass = null;
let colour = '#e2a03f';
let down = null;
let moved = 0;
let solid = false;

const centre = () => ({ x: host.clientWidth / 2, y: host.clientHeight / 2 });
function sit(d, jump) { if (glass) glass.flyTo({ ...centre(), d }, jump); }

import('/glass.js').then(({ mount }) => {
  // The small nebula inside, gas and twinkling stars, not the default smoke.
  glass = mount(host, { color: colour, inside: 'nebula', alone: true, capped: true });
  if (!glass) { host.classList.add('plain'); return; }
  glass.setFollow(false);
  if (glass.setFree) glass.setFree(true);   // it slides out past the screen's edge when tucked
  sit(D, true);
  paintKind();
}).catch(() => host.classList.add('plain'));

// Tucked at an edge ('left' | 'right', eye.js): only the arrow there is solid, and it is pressed or slid.
let docked = '';
const tab = document.getElementById('tab');

// Only the ball is solid. The corners let the mouse through; a drag keeps it until it ends.
function hit(e) {
  const c = centre();
  let on;
  if (docked) {
    const r = tab.getBoundingClientRect();
    on = e.clientX >= r.left - 2 && e.clientX <= r.right + 2 && e.clientY >= r.top - 2 && e.clientY <= r.bottom + 2;
  } else on = Math.hypot(e.clientX - c.x, e.clientY - c.y) <= D / 2 + 2;
  if (on !== solid && !down) { solid = on; window.eye.solid(on); }
}
document.addEventListener('mousemove', hit);
document.addEventListener('mouseleave', () => { if (solid && !down) { solid = false; window.eye.solid(false); } });

host.addEventListener('pointerdown', (e) => {
  if (e.button !== 0 || !solid) return;
  down = { x: e.screenX, y: e.screenY };
  moved = 0;
  host.setPointerCapture(e.pointerId);
  if (!docked) sit(D * 0.9, false);    // a press gives, and springs back on its own (the jelly)
});
host.addEventListener('pointermove', (e) => {
  if (!down) return;
  const dx = e.screenX - down.x;
  const dy = e.screenY - down.y;
  if (!dx && !dy) return;
  moved += Math.abs(dx) + Math.abs(dy);
  down = { x: e.screenX, y: e.screenY };
  window.eye.move(dx, dy);
});
host.addEventListener('pointerup', (e) => {
  if (down && moved < 5) window.eye.ball('click');
  else if (down && !docked) window.eye.ball('drop');   // dropped: at an edge, it tucks in there
  down = null;
  if (!docked) sit(D, false);
  hit(e);
});
host.addEventListener('contextmenu', (e) => { e.preventDefault(); if (solid) window.eye.ball('menu'); });

window.eye.onMinion((c) => {
  colour = c;
  host.style.setProperty('--c', c);
  if (glass) glass.setColor(c);
});
// The panel's ball's moods (eye.js): idle · listening · thinking · speaking · thinking_speaking. And
// what moves it in them: the user's voice while it listens, its own while it speaks (glass.js).
window.eye.onMood((mood) => {
  host.classList.toggle('awake', mood !== 'idle');
  if (glass) glass.setMood(mood);
});
// What it does now, on the ball itself: one of six kinds. The tool's name becomes its kind
// (status-marks.js toolKind), and plain thinking keeps thinking's drops (glass.js takes only the six). A kind that comes before the
// ball is up waits for it.
let kindTool = '';
let toolKind = null;
import('/status-marks.js').then((m) => { toolKind = m.toolKind; paintKind(); }).catch(() => {});
function paintKind() {
  if (glass && glass.setKind && toolKind) glass.setKind(kindTool ? toolKind(kindTool) : '');
}
window.eye.onKind((tool) => { kindTool = tool; paintKind(); });
// In and out, smoothly. The ball moves on its own springs (glass.js flyTo, the panel ball's jelly) -- no second kind of motion.
// Tucking: held where it was (the window has just moved by `shift`), then sent past the edge, a little
// smaller; when it is out -- asked of the ball itself, frame by frame, not guessed by a timer -- it stops
// drawing and the arrow slides in (eye-ball.html). Coming out: the arrow slides away, and the ball comes
// in from beyond the edge (`gap` px past the window) to its place, and settles. A newer move cancels
// an older one. Reduced motion: no slides, the same end.
const calm = () => window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
let motion = 0;
const OUT_MS = 700;           // the longest a slide out is waited for; the springs take ~250 ms
function whenOut(side, then) {
  const ticket = ++motion;
  const t0 = performance.now();
  const W = host.clientWidth;
  const step = () => {
    if (ticket !== motion) return;
    const b = glass && glass.ballAt();
    const out = !b || (side === 'right' ? b.x - b.d / 2 >= W : b.x + b.d / 2 <= 0);
    if (out || performance.now() - t0 > OUT_MS) then(); else requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
window.eye.onDock(({ side, shift, gap }) => {
  const was = docked;
  docked = side;
  host.classList.toggle('docked', !!side);
  const W = host.clientWidth;
  const H = host.clientHeight;
  const slide = !!glass && !calm();
  if (side) {
    host.classList.toggle('left', side === 'left');
    host.classList.toggle('right', side === 'right');
    host.classList.remove('tabbed');
    const tuck = () => host.classList.add('tucked', 'tabbed');
    if (!slide) { motion++; tuck(); }
    else {
      glass.flyTo({ x: W / 2 + shift, y: H / 2, d: D }, true);
      glass.flyTo({ x: side === 'right' ? W + D : -D, y: H / 2, d: D * 0.7 });
      whenOut(side, tuck);
    }
  } else {
    motion++;
    host.classList.remove('tabbed', 'tucked');
    if (slide && was) glass.flyTo({ x: was === 'right' ? W + gap + D * 0.4 : -gap - D * 0.4, y: H / 2, d: D * 0.7 }, true);
    sit(D, !slide);
  }
  // The window moved under a still mouse: what is solid now is asked again at the next move.
  if (solid) { solid = false; window.eye.solid(false); }
});
// To the taskbar and back: it shrinks into itself and fades (eye.js hides the window after), and
// grows back on its springs when shown.
window.eye.onAway((on) => {
  motion++;
  host.classList.toggle('away', on);
  const slide = !!glass && !calm();
  if (on) { if (slide) glass.flyTo({ x: host.clientWidth / 2, y: host.clientHeight / 2 + D * 0.25, d: D * 0.2 }); }
  else if (!docked) sit(D, !slide);
});
window.eye.onMic((v) => { if (glass) glass.setMic(v); });
window.eye.onLevel((v) => { if (glass) glass.setLevel(v); });
window.eye.onSize((d) => {
  D = Number(d) || D;
  host.style.setProperty('--d', `${D}px`);
  sit(D, true);
});
