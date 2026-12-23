import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

class Element {
  children = []; dataset = {}; handlers = {}; attrs = {}
  classList = { toggle() {}, add() {} }
  append(...children) { this.children.push(...children) }
  replaceChildren(...children) { this.children = children }
  setAttribute(key, value) { this.attrs[key] = value }
  addEventListener(key, fn) { this.handlers[key] = fn }
  focus() { document.activeElement = this }
  contains(node) { return node === this || this.children.some(c => c.contains(node)) }
}
globalThis.document = {
  createElement: () => new Element(), createElementNS: () => new Element(),
  addEventListener() {}, activeElement: null,
}
// A data: URL has no folder, so the module's own './x.js' imports are pointed at ui/ first.
const beside = (text) => text.replace(/from '\.\/([\w-]+\.js)'/g,
  (_, file) => `from '${new URL(`../ui/${file}`, import.meta.url)}'`)
const source = beside(readFileSync(new URL('../ui/menu.js', import.meta.url), 'utf8'))
const { makeMenu } = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'))

test('switching provider replaces options and never labels an unknown model as Opus', () => {
  const picked = []
  const menu = makeMenu({ label: 'model', items: [{ value: 'claude-opus-5', label: 'Opus 5' }],
    value: '', onPick: value => picked.push(value) })
  const [trigger, panel] = menu.el.children
  assert.equal(trigger.children[0].textContent, 'Not set')     // node has no page: English
  menu.setItems([{ value: 'gpt-6-astra', label: 'GPT-6 Astra' }])
  menu.value = 'gpt-6-astra'
  assert.equal(trigger.children[0].textContent, 'GPT-6 Astra')
  assert.deepEqual(panel.children.map(li => li.dataset.value), ['gpt-6-astra'])
  menu.value = 'unknown-model'
  assert.equal(trigger.children[0].textContent, 'unknown-model')
  panel.children[0].handlers.click()
  assert.deepEqual(picked, ['gpt-6-astra'])
})

test('a locked row is seen, not chosen, and its mark explains it', () => {
  const picked = [], explained = []
  const menu = makeMenu({ label: 'model', value: 'opus', onPick: value => picked.push(value), items: [
    { value: 'opus', label: 'Opus 5.5' },
    { value: 'fable', label: 'Fable 5.1', locked: true, onInfo: item => explained.push(item.value) },
  ] })
  const [, panel] = menu.el.children
  const fable = panel.children[1]
  assert.equal(fable.attrs['aria-disabled'], 'true')
  fable.handlers.click()
  assert.deepEqual(picked, [])
  assert.equal(menu.value, 'opus')
  const mark = fable.children.find(c => c.className === 'menu-why')
  assert.equal(mark.textContent, '!')
  mark.handlers.click({ stopPropagation() {} })
  assert.deepEqual(explained, ['fable', 'fable'])
})
