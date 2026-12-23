/* The window's own error log (desktop/shell-errors.js). What is pinned: an uncaught error and a dropped promise land in
   the file, cleaned the way the panel's errors.log is; the file is capped; the entry point installs it for
   every edition before anything else can fail. */
import test, { after } from 'node:test'
import assert from 'node:assert/strict'
import { EventEmitter } from 'node:events'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'

const require = createRequire(import.meta.url)
const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = path.join(HERE, '..')
const errors = require('../desktop/shell-errors.js')

// Removed when the file's tests end: they were left in the temp folder, one a test, every run.
const made = []
const tmp = () => { const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'shell-errors-')); made.push(dir); return dir }
after(() => { for (const dir of made) fs.rmSync(dir, { recursive: true, force: true, maxRetries: 5 }) })

test('an uncaught error and a dropped promise are written, cleaned', () => {
  const dir = tmp()
  const proc = new EventEmitter()
  const app = new EventEmitter()
  const file = errors.install({ dir, proc, app, edition: 'engineers' })
  assert.equal(file, path.join(dir, 'logs', 'window-errors.log'))
  const err = new Error('boom at C:\\Users\\Some One\\x token=abc123 sk-abcdefghijklmnopqrstu me@example.com')
  proc.emit('uncaughtException', err)
  proc.emit('unhandledRejection', 'plain reason')
  app.emit('render-process-gone', {}, { getURL: () => 'eye://ball/x' }, { reason: 'crashed', exitCode: 3 })
  app.emit('child-process-gone', {}, { type: 'GPU', reason: 'clean-exit', exitCode: 0 })   // not an error
  const text = fs.readFileSync(file, 'utf8')
  assert.match(text, /\[engineers\] uncaught ---/)
  assert.match(text, /boom at C:\\Users\\…\\x token=… sk-… …@example\.com/)
  assert.doesNotMatch(text, /Some One|abc123|me@/)
  assert.match(text, /\[engineers\] unhandled promise ---\nplain reason/)
  assert.match(text, /page gone ---\nreason: crashed · exit: 3 · eye:/)
  assert.doesNotMatch(text, /helper gone/)
})

test('a failing log never throws, and the file is capped with one old file', () => {
  const dir = tmp()
  const file = path.join(dir, 'logs', 'w.log')
  const log = errors.writer(file, 200)
  for (let i = 0; i < 20; i++) log('kind', 'x'.repeat(50))
  assert.ok(fs.statSync(file).size < 400)
  assert.ok(fs.existsSync(`${file}.1`))
  assert.equal(fs.readdirSync(path.dirname(file)).length, 2)
  // a folder where the file should be: no throw
  const blocked = path.join(dir, 'blocked')
  fs.mkdirSync(path.join(blocked, 'logs', 'window-errors.log'), { recursive: true })
  assert.doesNotThrow(() => errors.writer(path.join(blocked, 'logs', 'window-errors.log'))('k', 'd'))
})

test('the cleaning keeps step with the panel\'s errors.log', () => {
  // Every kind of thing error_log.py takes out has its line here too: one pattern each, same count.
  const py = fs.readFileSync(path.join(ROOT, 'error_log.py'), 'utf8')
  const block = py.slice(py.indexOf('_SCRUB = ['), py.indexOf('\n]', py.indexOf('_SCRUB = [')))
  const pyCount = (block.match(/re\.compile\(/g) || []).length
  const js = fs.readFileSync(path.join(ROOT, 'desktop', 'shell-errors.js'), 'utf8')
  const jsBlock = js.slice(js.indexOf('const SCRUB = ['), js.indexOf('\n];', js.indexOf('const SCRUB = [')))
  assert.equal((jsBlock.match(/^\s+\[\//gm) || []).length, pyCount)
})

test('the entry point installs it for every edition, before the app is ready', () => {
  const main = fs.readFileSync(path.join(ROOT, 'desktop', 'main.js'), 'utf8')
  const at = main.indexOf("require('./shell-errors').install(")
  assert.ok(at > 0)
  assert.ok(at < main.indexOf('app.whenReady()'))
  assert.match(main.slice(at - 120, at + 160), /if \(KNOWN\) \{[\s\S]*edition: EDITION/)
})

test('a page capture in the window catches its own failure', () => {
  // UnknownVizError from the tab colour's capture, three times in their log: a capture
  // raced against a timeout must catch on the promise itself, or a late failure goes unhandled.
  const main = fs.readFileSync(path.join(ROOT, 'desktop', 'main.js'), 'utf8')
  const calls = main.match(/capturePage\([^)]*\)[^;\n]*/g) || []
  assert.ok(calls.length > 0)
  for (const call of calls) assert.match(call, /\.catch\(/)
})
