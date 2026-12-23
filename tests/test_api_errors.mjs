// Applied test draft. Canonical copy: tests/test_api_errors.mjs.
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import assert from 'node:assert/strict'
import { t } from '../ui/i18n.js'
const app = readFileSync(new URL('../ui/app.js', import.meta.url), 'utf8')
const source = app.slice(app.indexOf('async function api('), app.indexOf('function show(text'))
// api() says its failure through the page's words: the real t(), English in node.
const make = fetch => new Function('seat', 'fetch', 't', source + '; return api')(async()=>{}, fetch, t)
test('JSON service error preserves status and readable reason', async () => {
  const api = make(async()=>({ok:false,status:409,json:async()=>({error:'الدور انتهى'})}))
  await assert.rejects(api('/api/task-guidance'), e=>e.status===409 && e.message==='الدور انتهى')
})
test('HTTP failure without JSON is distinct from a network failure', async () => {
  const api = make(async()=>({ok:false,status:503,json:async()=>{throw new Error('not JSON')}}))
  await assert.rejects(api('/api/ask'), e=>e.status===503 && e.message.includes('503'))
  const offline=make(async()=>{throw new TypeError('offline')})
  await assert.rejects(offline('/api/ask'), e=>e.status===undefined)
})
