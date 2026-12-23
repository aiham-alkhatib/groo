/* Copy, as Claude Code has it on every reply (parity item ③). The clipboard answers on
   127.0.0.1, which the browser counts as secure; the textarea is for a browser that says no anyway. */
export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {}
  const area = document.createElement('textarea')
  area.value = text
  area.setAttribute('readonly', '')
  area.className = 'copy-scratch'
  document.body.append(area)
  area.select()
  let ok = false
  try { ok = document.execCommand('copy') } catch {}
  area.remove()
  return ok
}
