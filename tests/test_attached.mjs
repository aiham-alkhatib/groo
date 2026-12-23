/* A picture pasted with a message (ui/attached.js).

   What must hold: a paste of a picture becomes a chip and not text, a paste of text stays text; the
   message gets a line per file once its upload landed, waits for one still going and leaves out a failed
   one; the chat draws the lines as the pictures and not as words; chips are the agent's on screen only. */
import { test } from 'node:test'
import assert from 'node:assert/strict'

class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.hidden = false; this.listeners = {}; this.className = ''; this.title = ''
    this.classList = { add: (c) => { this.className += ` ${c}` }, remove: (c) => { this.className = this.className.replace(` ${c}`, '').replace(c, '') } } }
  append(...k) { this.children.push(...k) }
  remove() { this.gone = true }
  addEventListener(type, fn) { this.listeners[type] = fn }
}
globalThis.document = { createElement: (tag) => new Node(tag) }
globalThis.URL.createObjectURL = () => 'blob:x'
globalThis.URL.revokeObjectURL = () => {}

const { splitFiles, picturesIn, pastedName, makeTray, fileUrl, isPicture } = await import('../ui/attached.js')

const png = (name = 'image.png') => ({ name, type: 'image/png' })

test('the file lines come out of their words and give their paths', () => {
  const [said, files] = splitFiles('what is this?\n[[file: Inbox/pasted-1.png]]\n[[file: Inbox/a b.pdf]]')
  assert.equal(said, 'what is this?')
  assert.deepEqual(files, ['Inbox/pasted-1.png', 'Inbox/a b.pdf'])
  assert.deepEqual(splitFiles('[[file: Inbox/x.png]]'), ['', ['Inbox/x.png']])
  assert.deepEqual(splitFiles('a [[file: x]] inside a line stays'), ['a [[file: x]] inside a line stays', []])
  assert.ok(isPicture('Inbox/x.JPG') && !isPicture('Inbox/x.pdf'))
  assert.equal(fileUrl('m', 'Inbox/a b.png'), '/api/file?minion=m&folder=Inbox&name=a%20b.png')
})

test('a picture on the clipboard is a picture; text beside it keeps the paste as text', () => {
  const clip = (text, files) => ({ getData: (k) => (k === 'text/plain' ? text : ''), files })
  assert.equal(picturesIn(clip('', [png(), { name: 'a.txt', type: 'text/plain' }])).length, 1)
  assert.equal(picturesIn(clip('copied words', [png()])).length, 0)
  assert.equal(picturesIn(null).length, 0)
})

test('a pasted picture is named for the moment, not "image.png"', () => {
  assert.equal(pastedName(png(), new Date(2026, 9, 16, 9, 5, 7)), 'pasted-2026-10-16-090507.png')
  assert.equal(pastedName({ type: 'image/jpeg' }, new Date(2026, 0, 2, 3, 4, 5)), 'pasted-2026-01-02-030405.jpg')
})

test('the message gets a line per landed file, waits for one going, and leaves a failed one out', async () => {
  let release
  const names = []
  const upload = (file, name) => {
    names.push(name)
    if (file.name === 'slow.png') return new Promise((r) => { release = () => r({ where: 'Inbox', name }) })
    if (file.name === 'bad.png') return Promise.reject(new Error('too big'))
    return Promise.resolve({ where: 'Inbox', name })
  }
  const tray = makeTray({ upload })
  tray.add([png('a.png'), png('slow.png'), png('bad.png')], 'm')
  assert.equal(tray.el.hidden, false)
  const lines = tray.lines('m')
  setTimeout(() => release(), 5)
  assert.deepEqual(await lines, ['[[file: Inbox/a.png]]', '[[file: Inbox/slow.png]]'])
  assert.ok(tray.has('m'))
  tray.clear('m')
  assert.equal(tray.has('m'), false)
  assert.equal(tray.el.hidden, true)
})

test('chips belong to their agent: another agent on screen hides them and sends none', async () => {
  const tray = makeTray({ upload: (f, name) => Promise.resolve({ where: 'Inbox', name }) })
  tray.add([png('a.png')], 'm')
  tray.show('other')
  assert.equal(tray.el.hidden, true)
  assert.deepEqual(await tray.lines('other'), [])
  tray.show('m')
  assert.equal(tray.el.hidden, false)
  assert.deepEqual(await tray.lines('m'), ['[[file: Inbox/a.png]]'])
})
