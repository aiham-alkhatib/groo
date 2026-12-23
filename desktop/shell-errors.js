// The window's own errors, in a log.
//
// Why: the eye's taskbar button ended in a main-process error on their machine the same day, and nothing
// anywhere kept it -- Electron shows a box and forgets. The panel's Python side has had errors.log since
// (error_log.py); this is the same for the window: every edition, every window, the
// eye's included, since they all run in this one process.
//
// What is kept: an error the main process did not catch, a promise nobody handled, and a page or helper
// process that died -- one line of time and kind, then the stack. Nothing is shown on screen: Electron's
// own box printed the stack with the program's paths in it, which the product never shows (rule 5½).
// The program goes on, as it did after the box.
//
// The log stays on this machine and is never sent. Things that are the person's are taken out before
// a line is written -- the same list as error_log.py, kept in step by a test. Capped: the file and one
// old file beside it, so it never passes twice CAP. A file of its own (window-errors.log), not
// errors.log: two processes rotating one file would cut each other's lines.
'use strict';
const fs = require('fs');
const path = require('path');

const CAP = 512 * 1024;
const NAME = 'window-errors.log';

// Mirrors error_log._SCRUB (tests/test_shell_errors.mjs reads both).
const SCRUB = [
  [/([a-z]:[\\/]+users[\\/]+|\/[a-z]\/users\/|\/home\/)[^\\/"'\r\n]+/gi, '$1…'],
  [/(token=)[^&\s"']+/gi, '$1…'],
  [/(https?:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?\/[^\s"']*#)[^&\s"']+/gi, '$1…'],
  [/((?:refresh|access|id)_token["']?\s*[=:]\s*["']?)[^\s,;&"'}]+/gi, '$1…'],
  [/(bearer\s+)[a-z0-9._~+/=-]+/gi, '$1…'],
  [/sk-[A-Za-z0-9_-]{16,}/g, 'sk-…'],
  [/AIza[0-9A-Za-z_-]{30,}/g, 'AIza…'],
  [/-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----/g, '[private key]'],
  [/\b[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@([a-z0-9-]+(?:\.[a-z0-9-]+)+)\b/gi, '…@$1'],
];

function scrub(text) {
  let out = String(text);
  for (const [pattern, replacement] of SCRUB) out = out.replace(pattern, replacement);
  return out;
}

function describe(err) {
  if (err && err.stack) return String(err.stack);
  if (err && typeof err === 'object') { try { return JSON.stringify(err); } catch { /* below */ } }
  return String(err);
}

// One entry: never throws -- a log that fails must not become the next error.
function writer(file, cap = CAP) {
  return (kind, detail) => {
    try {
      fs.mkdirSync(path.dirname(file), { recursive: true });
      try {
        if (fs.statSync(file).size >= cap) fs.renameSync(file, `${file}.1`);   // the old one is replaced
      } catch { /* no file yet */ }
      // Local time, like errors.log beside it (a UTC stamp read two hours off on the user's machine).
      const d = new Date();
      const p2 = (n) => String(n).padStart(2, '0');
      const stamp = `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`;
      fs.appendFileSync(file, scrub(`--- ${stamp} ${kind} ---\n${detail}\n`), 'utf8');
    } catch { /* nothing more to do */ }
  };
}

// The folder: beside this edition's panel state (its address file's folder), in logs/ -- where
// errors.log is. `proc` and `app` are passed so a test can hand in stand-ins.
function install({ dir, proc = process, app = null, edition = '' } = {}) {
  if (!dir) return null;
  const file = path.join(dir, 'logs', NAME);
  const log = writer(file);
  const tag = edition ? `[${edition}] ` : '';
  proc.on('uncaughtException', (err) => log(`${tag}uncaught`, describe(err)));
  proc.on('unhandledRejection', (err) => log(`${tag}unhandled promise`, describe(err)));
  if (app) {
    // A page that died (the panel, the bar, the eye's ball or bubble): which kind of page, and why.
    app.on('render-process-gone', (_e, wc, details) => {
      let url = '';
      try { url = wc && wc.getURL ? new URL(wc.getURL()).protocol : ''; } catch { /* none */ }
      log(`${tag}page gone`, `reason: ${details && details.reason} · exit: ${details && details.exitCode} · ${url}`);
    });
    app.on('child-process-gone', (_e, details) => {
      if (details && details.reason === 'clean-exit') return;
      log(`${tag}helper gone`, `type: ${details && details.type} · reason: ${details && details.reason} · exit: ${details && details.exitCode}`);
    });
  }
  return file;
}

module.exports = { install, scrub, writer, CAP, NAME };
