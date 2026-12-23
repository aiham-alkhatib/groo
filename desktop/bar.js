const nav = document.getElementById('spaces');

// Tell the shell where the active tab sits, so it can read the page's colour
// right under it.
function report() {
  const on = nav.querySelector('[aria-current]');
  if (!on) return;
  const r = on.getBoundingClientRect();
  window.shell.tabAt(r.left, r.right);
}

function mark(id) {
  for (const b of nav.children) {
    if (b.dataset.id === id) b.setAttribute('aria-current', 'page');
    else b.removeAttribute('aria-current');
  }
  report();
}

window.shell.spaces().then(({ spaces, active }) => {
  for (const s of spaces) {
    const b = document.createElement('button');
    b.textContent = s.label;
    b.dataset.id = s.id;
    b.addEventListener('click', () => window.shell.open(s.id));
    nav.append(b);
  }
  mark(active);
  document.fonts.ready.then(report);
});
window.shell.onActive(mark);

/* The keep-awake eye, the profile and the settings, beside the window's own buttons:
. The panel answers each press (ui/shellbar.js) and gives the words in its language; until
   it first answers, the three stay hidden. */
const tools = document.getElementById('tools');
const svg = (body, cls = '') => `<svg class="${cls}" viewBox="0 0 20 20" aria-hidden="true">${body}</svg>`;
const GEAR = (() => {
  const pts = [];
  for (let k = 0; k < 8; k++) {
    const a = (Math.PI * 2 * k) / 8, step = (Math.PI * 2) / 8;
    for (const [f, r] of [[-0.3, 5.7], [-0.17, 7.6], [0.17, 7.6], [0.3, 5.7]]) {
      pts.push(`${(10 + r * Math.cos(a + f * step)).toFixed(2)} ${(10 + r * Math.sin(a + f * step)).toFixed(2)}`);
    }
  }
  return `<path d="M${pts.join(' L')}Z"/><circle cx="10" cy="10" r="2.4"/>`;
})();
const EYE_OPEN = '<path d="M2.5 10.5s2.8-5 7.5-5 7.5 5 7.5 5-2.8 5-7.5 5-7.5-5-7.5-5z"/><circle cx="10" cy="10.5" r="2.3"/>';
const EYE_SHUT = '<path d="M2.8 10.5c1.9 2.5 4.3 3.7 7.2 3.7s5.3-1.2 7.2-3.7"/><path d="M5.4 13.3l-1 1.5M10 14.4v1.8M14.6 13.3l1 1.5"/>'
  + '<path class="z z1" d="M11.6 4.6h2.6l-2.6 2.8h2.6"/><path class="z z2" d="M15.4 1.8h1.8l-1.8 2h1.8"/>';
const PROFILE = '<circle cx="10" cy="7.5" r="2.8"/><path d="M4.5 16c.6-2.8 2.8-4.3 5.5-4.3s4.9 1.5 5.5 4.3"/>';

function tool(name, inside) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'tool';
  b.dataset.tool = name;
  b.innerHTML = inside;
  tools.append(b);
  return b;
}
const eye = tool('awake', svg('<rect x="3" y="4" width="14" height="10" rx="2"/><path d="M7 17h6M10 14v3"/>', 'eye-open') + svg('<path d="M14 3a7 7 0 1 0 3 11A7 7 0 0 1 14 3z"/>', 'eye-shut'));
const vision = tool('eye', svg(EYE_OPEN));
let eyeWords = {};
function paintEye(state) {
  if (!state) return;
  vision.setAttribute('aria-pressed', String(state.on === true));
  name(vision, state.on ? eyeWords.eyeOff : eyeWords.eyeOn);
}
vision.addEventListener('click', async () => {
  vision.disabled = true;
  try { paintEye(await window.shell.toggleEye()); } finally { vision.disabled = false; }
});
const profile = tool('profile', svg(PROFILE));
const settings = tool('settings', svg(GEAR));

function name(b, word) { b.title = word; b.setAttribute('aria-label', word); }
function paint(state) {
  if (!state || !state.words) return;   // no answer: keep what is shown
  eyeWords = state.words;
  window.shell.eye().then(paintEye);
  const now = !state.on ? 'off' : state.held ? 'on' : 'refused';
  eye.dataset.state = now;
  eye.setAttribute('aria-pressed', String(state.on === true));
  name(eye, state.words[now]);
  name(profile, state.words.profile);
  name(settings, state.words.settings);
  tools.hidden = false;
}
eye.addEventListener('click', async () => {
  eye.disabled = true;
  try { paint(await window.shell.toggleAwake()); } finally { eye.disabled = false; }
});
profile.addEventListener('click', () => window.shell.profile());
settings.addEventListener('click', () => window.shell.settings());
window.shell.onAwake(paint);
window.shell.awake().then(paint);
window.shell.onCloth(([r, g, b]) => document.documentElement.style.setProperty('--cloth', `rgb(${r}, ${g}, ${b})`));
addEventListener('resize', report);
