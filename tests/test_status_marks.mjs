/* The status mark: which of the eight a moment is.

   Run with: node --test tests/test_status_marks.mjs */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { kindOf, toolKind } from '../ui/status-marks.js'

test('nothing on, no mark; a question or a permission is waiting', () => {
  assert.equal(kindOf({}), '')
  assert.equal(kindOf({ facts: { working: true, waiting: true }, tool: 'Edit' }), 'wait')
})

test('working with no tool yet, or speaking, is thinking', () => {
  assert.equal(kindOf({ facts: { working: true } }), 'think')
  assert.equal(kindOf({ facts: { speaking: true }, tool: 'Read' }), 'think')
})

test('each tool by what it does', () => {
  const kinds = { Glob: 'find', Grep: 'find', Read: 'read', Edit: 'edit', Write: 'edit', MultiEdit: 'edit',
    WebSearch: 'web', WebFetch: 'web', Task: 'bg', Bash: 'run', PowerShell: 'run',
    mcp__minion__run_app: 'run', mcp__minion__pdf_lines: 'read', mcp__minion__hand_over: 'edit', run_app: 'run' }
  for (const [tool, kind] of Object.entries(kinds)) assert.equal(kindOf({ facts: { working: true }, tool }), kind, tool)
  assert.equal(toolKind('SomethingNew'), 'think')
})

test('the broker tools a locked minion has, each by what it does', () => {
  // edit_file and write_file must not show as thinking: a locked minion edits only through these.
  const kinds = { read_file: 'read', view_image: 'read', keep_reference: 'read', search_files: 'find', list_files: 'find',
    edit_file: 'edit', write_file: 'edit', hand_over: 'edit', run_app: 'run', run_skill_program: 'run',
    use_skill: 'think', update_tasks: 'think' }
  for (const [name, kind] of Object.entries(kinds)) assert.equal(toolKind(`mcp__minion__${name}`), kind, name)
})

test('only jobs beside the turn: the helper in the background', () => {
  assert.equal(kindOf({ jobs: 2 }), 'bg')
  assert.equal(kindOf({ facts: { working: true }, tool: 'Read', jobs: 2 }), 'read')
})

test('the mark is drawn on our logo: LOGO_D is the path of the logo file, at 34 px', async () => {
  const { readFileSync } = await import('node:fs')
  const { LOGO_D, SIZE } = await import('../ui/status-marks.js')
  const svg = readFileSync(new URL('../assets/groo/groo-mono.svg', import.meta.url), 'utf8')
  assert.equal(LOGO_D, svg.match(/<path[^>]* d="([^"]+)"/)[1])
  assert.equal(SIZE, 34)
})
