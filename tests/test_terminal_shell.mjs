/* The window's side of the terminal (desktop/terminal.js).

   What must hold: only the panel's own main frame starts a shell (not another page, not a frame inside
   the panel); a page writes only to its own shells; a reload or a close ends its shells; quitting waits
   for every shell to end (a live pty at quit crashed Electron, 0xC0000374); never more than eight.

   Run with: node --test "tests/*.mjs"
*/

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import os from 'node:os'
import path from 'node:path'

const require = createRequire(import.meta.url)
const { install, startIn } = require('../desktop/terminal.js')

function fakePty() {
  const spawned = []
  return {
    spawned,
    spawn(file, args, opts) {
      const p = { file, args, opts, written: [], killed: false, exit: null, data: null,
        onExit(fn) { p.exit = fn }, onData(fn) { p.data = fn }, write(d) { p.written.push(d) },
        resize(c, r) { p.size = [c, r] }, kill() { p.killed = true; setTimeout(() => p.exit?.({ exitCode: 0 }), 5) } }
      spawned.push(p)
      return p
    },
  }
}
function fakeContents(url) {
  const on = {}
  const wc = { url, sent: [], destroyed: false, on: (n, f) => { (on[n] ||= []).push(f) }, once: (n, f) => { (on[n] ||= []).push(f) },
    emit: (n) => (on[n] || []).forEach((f) => f()), getURL: () => url, isDestroyed: () => wc.destroyed, send: (...a) => wc.sent.push(a) }
  wc.mainFrame = { main: true }
  return wc
}
function setup() {
  const handlers = {}, listeners = {}, appOn = {}
  const ipcMain = { handle: (n, f) => { handlers[n] = f }, on: (n, f) => { listeners[n] = f } }
  let quits = 0
  const app = { on: (n, f) => { appOn[n] = f }, quit: () => { quits++ } }
  const pty = fakePty()
  const PANEL = 'http://127.0.0.1:8780'
  const shell = install({ ipcMain, app, pty, isPanel: (wc) => new URL(wc.getURL()).origin === PANEL })
  const ev = (wc, frame = wc.mainFrame) => ({ sender: wc, senderFrame: frame })
  return { handlers, listeners, appOn, pty, shell, ev, quits: () => quits, panel: fakeContents(`${PANEL}/?shell=bar`) }
}

test('only the panel main frame starts a shell', async () => {
  const s = setup()
  const other = fakeContents('http://localhost:5173/')
  assert.equal((await s.handlers['term:create'](s.ev(other))).ok, false)
  assert.equal((await s.handlers['term:create'](s.ev(s.panel, { main: false }))).ok, false)
  assert.equal(s.pty.spawned.length, 0)
  const got = await s.handlers['term:create'](s.ev(s.panel), { cols: 90, rows: 20 })
  assert.equal(got.ok, true)
  assert.equal(s.pty.spawned.length, 1)
  assert.deepEqual([s.pty.spawned[0].opts.cols, s.pty.spawned[0].opts.rows], [90, 20])
})

test('a page writes to its own shells only, and sees their output', async () => {
  const s = setup()
  const { id } = await s.handlers['term:create'](s.ev(s.panel))
  const stranger = fakeContents('http://127.0.0.1:8780/other')
  s.listeners['term:write'](s.ev(stranger), id, 'whoami\r')
  assert.deepEqual(s.pty.spawned[0].written, [])
  s.listeners['term:write'](s.ev(s.panel), id, 'dir\r')
  assert.deepEqual(s.pty.spawned[0].written, ['dir\r'])
  s.pty.spawned[0].data('C:\\> ')
  assert.deepEqual(s.panel.sent.at(-1), ['term:data', { id, data: 'C:\\> ' }])
})

test('a reload or a close of the page ends its shells', async () => {
  const s = setup()
  await s.handlers['term:create'](s.ev(s.panel))
  s.panel.emit('did-navigate')
  assert.equal(s.pty.spawned[0].killed, true)
  await s.handlers['term:create'](s.ev(s.panel))
  s.panel.emit('destroyed')
  assert.equal(s.pty.spawned[1].killed, true)
})

test('quitting waits for every shell to end', async () => {
  const s = setup()
  await s.handlers['term:create'](s.ev(s.panel))
  await s.handlers['term:create'](s.ev(s.panel))
  let stopped = false
  s.appOn['before-quit']({ preventDefault: () => { stopped = true } })
  assert.equal(stopped, true)
  assert.equal(s.quits(), 0)
  assert.ok(s.pty.spawned.every((p) => p.killed))
  await new Promise((r) => setTimeout(r, 30))
  assert.equal(s.quits(), 1)
  assert.equal(s.shell.count(), 0)
})

test('never more than eight', async () => {
  const s = setup()
  for (let i = 0; i < 8; i++) assert.equal((await s.handlers['term:create'](s.ev(s.panel))).ok, true)
  assert.deepEqual(await s.handlers['term:create'](s.ev(s.panel)), { ok: false, why: 'too-many' })
})

test('a folder that is not one starts in their home', () => {
  assert.equal(startIn('relative/path'), os.homedir())
  assert.equal(startIn('C:\\no\\such\\folder\\here'), os.homedir())
  assert.equal(startIn(os.tmpdir()), os.tmpdir())
})

test('the native spawn receives the requested existing agent folder without adding a cd command', async () => {
  const s = setup()
  const folder = path.resolve('ui')
  const got = await s.handlers['term:create'](s.ev(s.panel), { cwd: folder })
  assert.equal(got.ok, true)
  assert.equal(s.pty.spawned[0].opts.cwd, folder)
  assert.deepEqual(s.pty.spawned[0].written, [])
  assert.deepEqual(s.pty.spawned[0].args, ['-NoLogo'])
})
