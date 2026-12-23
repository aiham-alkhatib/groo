// The eye's ball is the panel's own ball (ui/glass.js), not a stand-in: the eye is the
// ball itself, with the same movements and animation.
//
// glass.js imports its parts from the server's root ('/jelly.js'), so a page loaded from a file cannot
// run it, and the ball must not wait for the panel to be up. So the ball's page comes from a scheme of
// the eye's own, answered in the eye's session only, and it answers exactly the files named below --
// the page and the modules the ball imports. Anything else, and any other host, is a 404.
const path = require('path');
const fs = require('fs');
const { protocol } = require('electron');

const SCHEME = 'minion-eye';
const HOST = 'ball';
const FILES = {
  '/eye-ball.html': ['desktop', 'eye-ball.html'],
  '/eye-ball.js': ['desktop', 'eye-ball.js'],
  '/glass.js': ['ui', 'glass.js'],
  '/status-marks.js': ['ui', 'status-marks.js'],
  '/glass-shaders.js': ['ui', 'glass-shaders.js'],
  '/jelly.js': ['ui', 'jelly.js'],
  '/ballbox.js': ['ui', 'ballbox.js'],
  '/i18n.js': ['ui', 'i18n.js'],
  '/lang/en.js': ['ui', 'lang', 'en.js'],
};
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8' };

// Before the app is ready, or not at all: a standard, secure scheme is what lets the page load modules.
function register() {
  protocol.registerSchemesAsPrivileged([{ scheme: SCHEME, privileges: { standard: true, secure: true } }]);
}

function serve(ses, root) {
  ses.protocol.handle(SCHEME, (request) => {
    let u;
    try { u = new URL(request.url); } catch { return new Response('', { status: 404 }); }
    const parts = u.host === HOST && Object.prototype.hasOwnProperty.call(FILES, u.pathname) ? FILES[u.pathname] : null;
    if (!parts) return new Response('', { status: 404 });
    try {
      const body = fs.readFileSync(path.join(root, ...parts));
      return new Response(body, { headers: { 'content-type': TYPES[path.extname(u.pathname)] } });
    } catch { return new Response('', { status: 404 }); }
  });
}

const ballUrl = () => `${SCHEME}://${HOST}/eye-ball.html`;

module.exports = { register, serve, ballUrl, SCHEME, FILES };
