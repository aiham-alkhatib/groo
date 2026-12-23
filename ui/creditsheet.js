/* Why a model is locked, and how to open it.

   The lock itself is the server's (model_list.locked): open only when the account's own usage answer
   shows the model would be paid for. This page only says so. Its facts are Anthropic's help centre,
   as read -- which plans pay for Fable from usage credits, and the menu path that switches
   them on -- and it links there rather than retelling more: the page that sells the credits is theirs,
   and a copy of it here would be wrong the day they change it.

   Nothing is bought here. The panel never sees a card or a payment -- the user pays on their site. */

import { showWindow, hideWindow, isShown } from './windows.js'
import { t } from './i18n.js'

const PLAN_NAMES = { pro: 'Pro', max: 'Max', free: 'Free', team: 'Team', enterprise: 'Enterprise' }

export function makeCreditSheet() {
  const veil = document.createElement('div')
  veil.className = 'sheet-veil win-veil'
  veil.hidden = true

  const box = document.createElement('div')
  box.className = 'sheet win-box credit-sheet'
  box.setAttribute('role', 'dialog')
  box.setAttribute('aria-modal', 'true')

  const head = document.createElement('div')
  head.className = 'sheet-head'
  const title = document.createElement('b')
  title.className = 'sheet-when'
  title.id = 'credit-sheet-title'
  box.setAttribute('aria-labelledby', title.id)
  const shut = document.createElement('button')
  shut.type = 'button'
  shut.className = 'sheet-shut'
  shut.setAttribute('aria-label', t('creditsheet.close'))
  shut.textContent = '×'
  head.append(title, shut)

  const body = document.createElement('div')
  body.className = 'credit-body'
  box.append(head, body)
  veil.append(box)

  let returnTo = null
  function close() {
    hideWindow(veil)
    returnTo?.focus?.()
  }
  shut.addEventListener('click', close)
  veil.addEventListener('mousedown', (event) => { if (event.target === veil) close() })
  addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && isShown(veil)) { event.stopPropagation(); close() }
  })

  const para = (text, cls = 'credit-text') => {
    const p = document.createElement('p')
    p.className = cls
    p.textContent = text
    return p
  }
  const heading = (text) => {
    const h = document.createElement('h3')
    h.className = 'credit-heading'
    h.textContent = text
    return h
  }

  function fill(row) {
    const name = row.label || row.value
    title.textContent = t('creditsheet.title', { name })
    const plan = PLAN_NAMES[String(row.plan || '').toLowerCase().split('_')[0]] || ''

    const steps = document.createElement('ol')
    steps.className = 'credit-steps'
    for (const line of [
      t('creditsheet.step.open'),
      t('creditsheet.step.enable'),
      t('creditsheet.step.funds'),
      t('creditsheet.step.back', { name }),
    ]) {
      const li = document.createElement('li')
      li.textContent = line
      steps.append(li)
    }

    const go = document.createElement('button')
    go.type = 'button'
    go.className = 'sheet-btn sheet-save credit-go'
    go.textContent = t('creditsheet.help')
    go.addEventListener('click', () => { if (row.help) window.open(row.help, '_blank', 'noopener') })
    go.hidden = !row.help

    body.replaceChildren(
      heading(t('creditsheet.why.title')),
      para(t('creditsheet.why.body', { name })),
      ...(plan ? [para(t('creditsheet.plan', { plan }), 'credit-text credit-plan')] : []),
      heading(t('creditsheet.how.title')),
      steps,
      para(t('creditsheet.payment'), 'sheet-hint'),
      go,
    )
  }

  return {
    el: veil,
    get open() { return isShown(veil) },
    show(row) {
      returnTo = document.activeElement
      fill(row || {})
      showWindow(veil)
      shut.focus()
    },
    close,
  }
}
