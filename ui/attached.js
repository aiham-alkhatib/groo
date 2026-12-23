/* Pictures and files with a message.

   A paste of a picture, or a file from the attach button, uploads at once to the agent's inbox (the same
   /api/upload the Files page uses) and sits above the box as a chip. Sent, each one rides at the end of
   the message as a line of its own, `[[file: Inbox/name.png]]`: the engine reads it as a path in its
   working folder (hub: uploads.NOTE_ATTACHED), and the notebook draws it as the picture (splitFiles).
   Taking a chip off leaves the file in the inbox: nothing here deletes. */
import { t } from './i18n.js'

export const FILE_OPEN = '[[file:'
const LINE = /^\[\[file:\s*([^\]\n]+?)\s*\]\]\s*$/gm
const PICTURE = /\.(png|jpe?g|gif|webp|bmp)$/i
export const MAX_FILES = 8

/* (the words without their file lines, the files' paths in the agent's folder). */
export function splitFiles(text) {
  const files = []
  const body = String(text || '').replace(LINE, (_, path) => { files.push(path); return '' })
  return [body.replace(/\n{3,}/g, '\n\n').trim(), files]
}

export const isPicture = (path) => PICTURE.test(path)

/* "Inbox/a b.png" -> the URL that serves it from this agent's folder. */
export function fileUrl(minion, path) {
  const at = path.lastIndexOf('/')
  return `/api/file?minion=${encodeURIComponent(minion)}&folder=${encodeURIComponent(at < 0 ? '' : path.slice(0, at))}`
    + `&name=${encodeURIComponent(path.slice(at + 1))}`
}

/* A pasted picture has no name of its own ("image.png"): it gets the moment it was pasted. */
export function pastedName(file, now = new Date()) {
  const p = (n) => String(n).padStart(2, '0')
  const ext = (file.type.split('/')[1] || 'png').replace('jpeg', 'jpg').replace(/[^a-z0-9]/g, '') || 'png'
  return `pasted-${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}-${p(now.getHours())}${p(now.getMinutes())}${p(now.getSeconds())}.${ext}`
}

/* The pictures in a paste, when the paste is a picture. Text with a picture beside it (a copy from a
   document) stays a paste of text. */
export function picturesIn(clipboard) {
  if (!clipboard || clipboard.getData?.('text/plain')) return []
  return [...(clipboard.files || [])].filter((f) => f.type.startsWith('image/'))
}

const X = '<svg viewBox="0 0 20 20" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M6 6l8 8M14 6l-8 8"/></svg>'
const DOC = '<svg viewBox="0 0 20 20" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3.5h5.5L15 7v9.5H6z"/><path d="M11.5 3.5V7H15"/></svg>'

/* The chips above the box. upload(file, name, minion) -> {where, name} or throws with the reason. */
export function makeTray({ upload, onChange = () => {} }) {
  const el = document.createElement('div')
  el.className = 'att-tray'
  el.hidden = true
  let items = []                              // {id, chip, minion, path?, promise, failed?}
  let on = null                               // the agent on screen

  function paint() {
    for (const i of items) i.chip.hidden = i.minion !== on
    el.hidden = !items.some((i) => i.minion === on)
    onChange()
  }

  function add(files, minion) {
    on = minion
    for (const file of files) {
      if (items.length >= MAX_FILES) break
      const name = file.name && file.name !== 'image.png' ? file.name : pastedName(file)
      const chip = document.createElement('span')
      chip.className = 'att-chip busy'
      chip.title = name
      if (file.type.startsWith('image/')) {
        const img = document.createElement('img')
        img.alt = ''
        img.src = URL.createObjectURL(file)
        img.onload = () => URL.revokeObjectURL(img.src)
        chip.append(img)
      } else {
        const icon = document.createElement('i')
        icon.innerHTML = DOC
        const label = document.createElement('span')
        label.textContent = name
        label.dir = 'auto'
        chip.append(icon, label)
      }
      const off = document.createElement('button')
      off.type = 'button'
      off.className = 'att-off'
      off.innerHTML = X
      off.title = off.ariaLabel = t('layout.composer.attach-remove')
      chip.append(off)
      const item = { id: crypto.randomUUID(), chip, minion }
      off.addEventListener('click', () => { items = items.filter((i) => i !== item); chip.remove(); paint() })
      item.promise = upload(file, name, minion).then((saved) => {
        item.path = `${saved.where}/${saved.name}`
        chip.classList.remove('busy')
      }, (why) => {
        item.failed = true
        chip.classList.remove('busy')
        chip.classList.add('bad')
        chip.title = `${name}: ${why?.message || t('app.upload.failed')}`
      })
      items.push(item)
      el.append(chip)
    }
    paint()
  }

  /* The lines for this message: waits for the uploads still going; a failed one is left out. */
  async function lines(minion) {
    const mine = items.filter((i) => i.minion === minion)
    await Promise.all(mine.map((i) => i.promise))
    return mine.filter((i) => i.path).map((i) => `${FILE_OPEN} ${i.path}]]`)
  }

  function clear(minion) {
    for (const i of items.filter((x) => x.minion === minion)) i.chip.remove()
    items = items.filter((i) => i.minion !== minion)
    paint()
  }

  /* Only the chips of the agent on screen show: switching agents does not carry a picture across. */
  function show(minion) {
    on = minion
    paint()
  }

  const has = (minion) => items.some((i) => i.minion === minion && !i.failed)
  return { el, add, lines, clear, show, has }
}
