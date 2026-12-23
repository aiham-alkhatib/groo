/* The files tab: what the user already has, and what has just arrived.

   It opens on their folders, because that is what a tab called "files" is for.
   Listing only an empty inbox would make it a tab about uploading rather than about files.

   Two levels, the way a gallery works: folders, then what is inside one.
   Each level keeps its own scroll position, so coming back from a folder
   puts them where the user left rather than at the top.

   The inbox rides above the folders, and only when something is in it. It is
   not a folder like the others: it is the one place where a file is waiting
   on a decision, and it disappears when there is nothing waiting.

   User reports and notes also appear at the root. Setup and card files stay hidden.

   Reading only. Nothing in this tab renames or deletes; the single thing it
   changes is moving a file out of the inbox, which can be taken back. */

import { t } from './i18n.js'
import { emptyState } from './emptystate.js'

const KB = 1024
const MB = KB * 1024
const PICTURES = new Set(['png', 'jpg', 'jpeg', 'webp', 'gif', 'avif'])
// Which colour family an extension's tile takes (alive.css). Unlisted ones stay in the page's ink.
const FAMILY = Object.fromEntries(Object.entries({
  pdf: 'pdf', doc: 'doc docx odt rtf pages', sheet: 'xls xlsx xlsm ods csv tsv numbers',
  slides: 'ppt pptx odp key', text: 'txt md markdown log', audio: 'mp3 wav m4a aac ogg opus flac weba',
  video: 'mp4 mov webm mkv avi', archive: 'zip rar 7z tar gz', code: 'py js mjs ts html css json yaml yml xml sh ps1',
}).flatMap(([family, exts]) => exts.split(' ').map((x) => [x, family])))

function size(bytes) {
  if (bytes >= MB) return t('files.size.mb', { n: (bytes / MB).toFixed(1) })
  if (bytes >= KB) return t('files.size.kb', { n: Math.round(bytes / KB) })
  return t('files.size.bytes', { n: bytes })
}

const UP = `<svg viewBox="0 0 20 20" width="14" height="14" fill="none"
  stroke="currentColor" stroke-width="1.4" stroke-linecap="round"
  stroke-linejoin="round" aria-hidden="true"><path d="M10 14V4.6"/>
  <path d="M6.2 8.2 10 4.4l3.8 3.8"/><path d="M3.6 15.4v.6a1.6 1.6 0 0 0 1.6 1.6h9.6a1.6 1.6 0 0 0 1.6-1.6v-.6"/></svg>`

const FOLDER = `<svg viewBox="0 0 20 20" width="17" height="17" fill="none"
  stroke="currentColor" stroke-width="1.35" stroke-linecap="round"
  stroke-linejoin="round" aria-hidden="true">
  <path d="M2.8 15.4V5.2a1.4 1.4 0 0 1 1.4-1.4h3l1.7 2h5.9a1.4 1.4 0 0 1 1.4 1.4v8.2a1.4 1.4 0 0 1-1.4 1.4H4.2a1.4 1.4 0 0 1-1.4-1.4Z"/></svg>`

const BACK = `<svg viewBox="0 0 20 20" width="14" height="14" fill="none"
  stroke="currentColor" stroke-width="1.5" stroke-linecap="round"
  stroke-linejoin="round" aria-hidden="true"><path d="M7.6 4.8 12.4 10l-4.8 5.2"/></svg>`

/* Five seconds, in one place because the wait and the words have to agree.
   Long enough to notice a wrong folder, short enough that the row is not
   still offering to undo something the user has forgotten doing. */
const UNDO_MS = 5000

export function makeFiles({ onPick, onMove, onUndo, onAsk, onFolder, onFile,
                            onOpen, onExtract, onSortAll, onDiscard, onDismiss, onStopSort } = {}) {
  const root = document.createElement('div')
  root.className = 'book-page files'
  root.hidden = true

  const head = document.createElement('div')
  head.className = 'files-head'
  const where = document.createElement('b')
  where.className = 'files-where'
  const pick = document.createElement('button')
  pick.type = 'button'
  pick.className = 'files-pick'
  pick.innerHTML = `${UP}<span>${t('files.upload')}</span>`
  pick.addEventListener('click', () => onPick?.())
  head.append(where, pick)

  const body = document.createElement('div')
  body.className = 'files-body'

  const note = document.createElement('p')
  note.className = 'files-note'

  root.append(head, body, note)

  let level = 'root'          // 'root' = folders · 'inside' = one · 'view' = a file
  let viewing = null          // { item, text } while looking at one file
  let folder = ''             // which one, when inside
  let tree = null             // the folders and their counts
  let inside = null           // one folder's contents
  let waiting = []            // the inbox
  let destinations = []       // where an inbox file may go
  let inboxName = ''
  let limits = { max_mb: 50, allow: [] }
  // Rows the server has not heard of yet: an upload in flight, or one that
  // failed. Kept apart from the listing so a refresh cannot erase a row the user is
  // still watching.
  let pending = new Map()
  // The one-press sort: whether the minion is deciding right now, and what it decided
  // last -- kept until the user says, because ten moved files need longer than five seconds to
  // check and each still offers its way back.
  let sorting = false
  let sortResult = null
  // The loading screen while it decides. No percentage and no fake steps: the call is
  // one question and one answer, so what is honest to show is who is deciding, about what, and for
  // how long so far.
  let sortInfo = null
  let sortTimer = null
  // Per level, so coming back lands where the user left. `back-behavior`.
  let scrolled = { root: 0, inside: 0, view: 0 }

  function remember() { scrolled[level] = root.scrollTop }

  /* Every minion keeps its own tab, so switching to one never shows another's files.
     All of the above is one minion's state; switching stashes it and brings the other's back -- the
     folder the user was in, an upload still going, a sort still running, a result not yet closed. */
  const contexts = new Map()
  function fresh() {
    return { level: 'root', viewing: null, folder: '', tree: null, inside: null, waiting: [], destinations: [],
             inboxName: '', limits: { max_mb: 50, allow: [] }, pending: new Map(), sorting: false,
             sortResult: null, sortInfo: null, scrolled: { root: 0, inside: 0, view: 0 } }
  }
  function stash(id) {
    contexts.set(id, { level, viewing, folder, tree, inside, waiting, destinations, inboxName, limits, pending,
                       sorting, sortResult, sortInfo, scrolled })
  }
  function unstash(id) {
    ({ level, viewing, folder, tree, inside, waiting, destinations, inboxName, limits, pending,
       sorting, sortResult, sortInfo, scrolled } = contexts.get(id) || fresh())
  }
  // Uploads report by name and keep going after a switch: their rows belong to the minion they went to.
  function pendingOf(who) {
    if (!who || who === at.minion) return pending
    if (!contexts.has(who)) contexts.set(who, fresh())
    return contexts.get(who).pending
  }

  /* ---- the inbox row: a file waiting on a decision ---------------------- */

  function row(item) {
    const line = document.createElement('div')
    line.className = 'file'
    const name = document.createElement('span')
    name.className = 'file-name'
    name.textContent = item.name
    name.title = item.name
    const meta = document.createElement('span')
    meta.className = 'file-meta'
    meta.textContent = size(item.size)
    line.append(name, meta)

    const act = document.createElement('div')
    act.className = 'file-act'
    // A folder name, not a path: the list comes from the server and the move
    // is refused unless the choice is one of these.
    const pickTo = document.createElement('select')
    pickTo.className = 'file-to'
    pickTo.setAttribute('aria-label', t('files.inbox.where-aria', { name: item.name }))
    const first = document.createElement('option')
    first.value = ''
    first.textContent = t('files.inbox.where-placeholder')
    pickTo.append(first)
    for (const name of destinations) {
      const option = document.createElement('option')
      option.value = name
      option.textContent = name
      pickTo.append(option)
    }
    const go = document.createElement('button')
    go.type = 'button'
    go.className = 'file-go'
    go.textContent = t('files.inbox.move')
    go.disabled = true
    pickTo.addEventListener('change', () => { go.disabled = !pickTo.value })
    go.addEventListener('click', () => onMove?.(item.name, pickTo.value, line))

    // Asking the minion is the other way to decide, and it writes the question
    // rather than sending it -- the rule the calendar's button follows too.
    const ask = document.createElement('button')
    ask.type = 'button'
    ask.className = 'file-ask'
    ask.textContent = t('files.inbox.ask')
    ask.title = t('files.inbox.ask-title')
    ask.addEventListener('click', () =>
      onAsk?.(t('files.inbox.ask-prompt', { name: item.name })))

    // Take it back out: into the inbox's hidden.removed folder, with a way back.
    const out = document.createElement('button')
    out.type = 'button'
    out.className = 'file-undo file-out'
    out.textContent = t('files.inbox.remove')
    out.title = t('files.inbox.remove-title')
    out.addEventListener('click', () => { out.disabled = true; onDiscard?.([item.name]) })

    act.append(pickTo, go, ask, out)
    line.append(act)
    return line
  }

  /* ---- one of their own files, in a folder -------------------------------- */

  function tile(item, where) {
    const cell = document.createElement('button')
    cell.type = 'button'
    cell.className = 'tile'
    cell.title = `${item.name} · ${size(item.size)}`

    const face = document.createElement('span')
    face.className = 'tile-face'
    if (PICTURES.has(item.ext)) {
      // The file itself, thumbnailed by the browser. Lazy, because a folder of
      // photographs should not fetch forty of them to show three.
      const img = document.createElement('img')
      img.loading = 'lazy'
      img.alt = ''
      img.src = `/api/file?minion=${encodeURIComponent(where.minion)}`
        + `&folder=${encodeURIComponent(where.folder)}`
        + `&name=${encodeURIComponent(item.name)}`
      face.append(img)
    } else {
      // The extension, said plainly. An icon per file type would be a guess
      // about what a `.docx` looks like; the letters are what the user already reads.
      // The family gives it a colour, so a folder of mixed files sorts itself by eye.
      const kind = document.createElement('span')
      kind.className = 'tile-kind'
      kind.textContent = item.ext || '—'
      face.dataset.kind = FAMILY[String(item.ext || '').toLowerCase().replace(/^\./, '')] || 'other'
      face.append(kind)
    }

    const name = document.createElement('span')
    name.className = 'tile-name'
    name.textContent = item.name.replace(/\.[^.]+$/, '')

    cell.append(face, name)

    // The line that makes a folder searchable by eye: the first real sentence
    // out of the file itself. Without it a grid of PDFs is a grid of the word
    // PDF, and the user has to remember which sheet looked like what.
    if (item.snippet) {
      const said = document.createElement('span')
      said.className = 'tile-said'
      said.textContent = item.snippet
      cell.append(said)
    } else if (item.text === false && item.can) {
      const mark = document.createElement('span')
      mark.className = 'tile-todo'
      mark.textContent = t('files.tile.no-text')
      cell.append(mark)
    }

    cell.addEventListener('click', () => { remember(); onOpen?.(where.folder, item) })
    return cell
  }

  function folderRow(item, path) {
    const line = document.createElement('button')
    line.type = 'button'
    line.className = 'folder' + (item.inbox ? ' folder-inbox' : '')
    const icon = document.createElement('span')
    icon.className = 'folder-icon'
    icon.innerHTML = FOLDER
    const name = document.createElement('span')
    name.className = 'folder-name'
    name.textContent = item.name
    const count = document.createElement('span')
    count.className = 'folder-count'
    // "فاضي" rather than "0": a zero next to a name reads as a score. And a
    // folder holding nothing but the minion's own.md writing is not empty --
    // saying so would send them hunting for corrections that are exactly where
    // they belong, so it names the tab they went to.
    count.textContent = item.files || item.folders
      ? [item.files ? t('files.folder.file-count', { n: item.files }) : '', item.folders ? t('files.folder.folder-count', { n: item.folders }) : '']
        .filter(Boolean).join(' · ')
      : (item.held ? t('files.folder.held') : t('files.folder.empty'))
    line.append(icon, name, count)
    line.addEventListener('click', () => { remember(); onFolder?.(path || item.name) })
    return line
  }

  /* ---- drawing ---------------------------------------------------------- */

  function draw(where) {
    body.replaceChildren()

    /* Level three: one file, and what it says.

       The point of this level is the text, not a preview of the page. A
       picture of a page tells them nothing the user cannot see from the tile; the
       words are what the user came for, and they are also what the minion reads --
       so what is on screen here is exactly what the minion has. */
    if (level === 'view' && viewing) {
      const back = document.createElement('button')
      back.type = 'button'
      back.className = 'files-back'
      back.innerHTML = `${BACK}<span>${folder || t('files.back')}</span>`
      back.addEventListener('click', () => { level = 'inside'; draw(where) })
      body.append(back)

      const title = document.createElement('b')
      title.className = 'view-name'
      title.textContent = viewing.item.name
      body.append(title)

      const row = document.createElement('div')
      row.className = 'view-act'
      const open = document.createElement('button')
      open.type = 'button'
      open.className = 'file-go'
      open.textContent = t('files.view.open')
      open.addEventListener('click', () => onFile?.(folder, viewing.item.name))
      row.append(open)
      if (!viewing.item.text) {
        const pull = document.createElement('button')
        pull.type = 'button'
        pull.className = 'file-ask'
        pull.textContent = viewing.busy ? t('files.view.reading') : t('files.view.extract')
        pull.disabled = Boolean(viewing.busy)
        pull.addEventListener('click', () => {
          pull.disabled = true
          pull.textContent = t('files.view.reading')
          onExtract?.(folder, viewing.item.name)
        })
        row.append(pull)
      }
      body.append(row)

      const said = document.createElement('div')
      said.className = 'view-text'
      if (viewing.text) {
        said.textContent = viewing.text
      } else {
        said.className += ' view-empty'
        said.textContent = viewing.why
          || t('files.view.no-text')
      }
      body.append(said)
      note.textContent = viewing.item.text
        ? t('files.view.what-minion-reads')
        : ''
      root.scrollTop = scrolled.view
      return
    }

    if (level === 'inside') {
      where && (where.folder = folder)
      const back = document.createElement('button')
      back.type = 'button'
      back.className = 'files-back'
      back.innerHTML = `${BACK}<span>${t('files.all-folders')}</span>`
      back.addEventListener('click', () => {
        remember()
        level = 'root'
        draw(where)
      })
      body.append(back)

      const items = inside?.items || []
      const dirs = items.filter((i) => i.kind === 'dir')
      const list = items.filter((i) => i.kind === 'file')
      // A folder inside a folder keeps its parent in the path it opens with,
      // or the second level would look up the wrong directory by the same name.
      for (const item of dirs) {
        body.append(folderRow({ name: item.name, files: 0, folders: 0 },
                              `${folder}/${item.name}`))
      }
      if (list.length) {
        const grid = document.createElement('div')
        grid.className = 'tiles'
        grid.append(...list.map((item) => tile(item, where)))
        body.append(grid)
      }
      where && (where.folder = folder)
      // One upload button: the empty page's own, so the head's is put away.
      pick.hidden = !list.length && !dirs.length
      if (!list.length && !dirs.length) {
        body.append(emptyState({ kind: 'files', title: t('empty.folder.title'), go: t('files.upload'), onGo: () => onPick?.() }))
      }
      note.textContent = list.length || dirs.length ? t('files.inside.count', { folder, n: list.length }) : ''
      root.scrollTop = scrolled.inside
      return
    }

    // While it sorts, the tab is its progress: the inbox cannot be changed under it.
    if (sorting) {
      body.append(progressView())
      // Uploading more while it sorts is allowed: those rows show under the progress and
      // the files wait in the inbox for the next sort -- this one decides only what was there when it began.
      // Once landed they stay listed here too (pictures uploaded mid-sort landed, and then
      // vanished from the screen, which read as "not uploaded").
      const deciding = new Set((sortInfo?.items || []).map((i) => i.name))
      const arrived = waiting.filter((w) => !deciding.has(w.name) && !pending.has(w.name))
      if (pending.size || arrived.length) {
        const more = document.createElement('div')
        more.className = 'files-inbox'
        const said = document.createElement('p')
        said.className = 'files-note'
        said.textContent = pending.size
          ? t('files.sorting.uploading')
          : t('files.sorting.arrived', { n: arrived.length })
        more.append(said, ...arrived.map(row), ...pending.values())
        body.append(more)
      }
      note.textContent = ''
      where.folder = ''
      root.scrollTop = 0
      return
    }

    // What the last one-press sort did, above everything: it is what the user is checking now.
    if (sortResult) body.append(sortedStrip(where))

    // The inbox first, and only when something is in it: it is a decision
    // waiting, not a folder, and an empty one is noise above their real files.
    const rows = [...waiting.map(row), ...pending.values()]
    if (rows.length) {
      const strip = document.createElement('div')
      strip.className = 'files-inbox'
      const top = document.createElement('div')
      top.className = 'files-inbox-top'
      const title = document.createElement('b')
      title.className = 'files-where'
      title.textContent = t('files.inbox.title', { name: inboxName })
      top.append(title)
      // One press for all of them. Only when there is something to sort and nothing still
      // uploading: sorting half a batch leaves them wondering which half.
      if (onSortAll && waiting.length && !pending.size) {
        const all = document.createElement('button')
        all.type = 'button'
        all.className = 'files-sort'
        all.disabled = sorting
        all.textContent = sorting ? t('files.sort.deciding') : t('files.sort.all', { n: waiting.length })
        all.title = t('files.sort.all-title')
        all.addEventListener('click', () => onSortAll?.())
        top.append(all)
      }
      if (onDiscard && waiting.length > 1 && !pending.size) {
        const clear = document.createElement('button')
        clear.type = 'button'
        clear.className = 'file-undo files-clear'
        clear.disabled = sorting
        clear.textContent = t('files.inbox.clear', { n: waiting.length })
        clear.title = t('files.inbox.clear-title')
        clear.addEventListener('click', () => { clear.disabled = true; onDiscard?.(waiting.map((w) => w.name)) })
        top.append(clear)
      }
      const said = document.createElement('p')
      said.className = 'files-note'
      said.textContent = sorting
        ? t('files.inbox.sorting-note')
        : t('files.inbox.note')
      strip.append(top, said, ...rows)
      body.append(strip)
    }

    const folders = (tree?.folders || []).filter((f) => !f.inbox || f.files)
    for (const item of folders) body.append(folderRow(item))
    where.folder = ''
    const files = tree?.files || []
    if (files.length) {
      const grid = document.createElement('div')
      grid.className = 'tiles'
      grid.append(...files.map((item) => tile(item, where)))
      body.append(grid)
    }

    // Nothing at all (the tour): the drawing and the upload under it, in place of a grey line.
    pick.hidden = !folders.length && !files.length && !waiting.length && !pending.size
    if (pick.hidden) {
      body.append(emptyState({ kind: 'files', title: t('empty.files.title'), go: t('files.upload'), onGo: () => onPick?.() }))
    }
    note.textContent = folders.length || files.length ? t('files.root.hint') : ''
    where.folder = ''
    root.scrollTop = scrolled.root
  }

  /* ---- the sort, as it happens (rebuilt) ----------------------------

     It shows what moved, what is done and what is moving now. A glowing orb with orbiting dots
     would look like any AI product rather than this panel, so it is the inbox itself:
     the same file rows, each saying where it stands, and a grain meter like the quota's.

     Built once and then changed in place. The first version redrew everything on every poll, which
     restarted its animation every two seconds -- the stutter the user saw. */

  const STATE_WORDS = { waiting: t('files.progress.waiting'), working: t('files.progress.working'), moved: '',
                        kept: t('files.progress.kept') }
  let progressEl = null

  function progressView() {
    const strip = document.createElement('div')
    strip.className = 'files-inbox files-progress'
    strip.setAttribute('role', 'status')
    strip.setAttribute('aria-live', 'polite')

    const top = document.createElement('div')
    top.className = 'files-inbox-top'
    const title = document.createElement('b')
    title.className = 'files-where'
    const stop = document.createElement('button')
    stop.type = 'button'
    stop.className = 'file-undo files-stop'
    stop.addEventListener('click', () => { stop.disabled = true; onStopSort?.() })
    top.append(title, stop)

    const gauge = document.createElement('div')
    gauge.className = 'files-progress-gauge'
    const bar = document.createElement('span')
    bar.className = 'meter-bar files-progress-bar'
    const fill = document.createElement('span')
    bar.append(fill)
    const counts = document.createElement('span')
    counts.className = 'files-note files-progress-counts'
    gauge.append(bar, counts)

    const list = document.createElement('div')
    list.className = 'files-progress-list'
    strip.append(top, gauge, list)
    progressEl = { strip, title, stop, fill, counts, list, rows: new Map() }
    paintProgress()
    clearInterval(sortTimer)
    sortTimer = setInterval(() => { if (strip.isConnected) paintCounts(); else clearInterval(sortTimer) }, 1000)
    return strip
  }

  function paintCounts() {
    if (!progressEl || !sortInfo) return
    const items = sortInfo.items
    const moved = items.filter((i) => i.state === 'moved').length
    const kept = items.filter((i) => i.state === 'kept').length
    const left = items.length - moved - kept
    const secs = Math.max(0, Math.floor((Date.now() - (sortInfo.since || Date.now())) / 1000))
    progressEl.counts.textContent = [t('files.progress.moved-count', { n: moved }), kept ? t('files.progress.kept-count', { n: kept }) : '',
      t('files.progress.left-count', { n: left }), secs ? t('files.progress.seconds', { n: secs }) : ''].filter(Boolean).join(' · ')
    progressEl.fill.style.width = items.length ? `${Math.round(((moved + kept) / items.length) * 100)}%` : '0%'
  }

  function paintProgress() {
    if (!progressEl || !sortInfo) return
    const { title, stop, list, rows } = progressEl
    const who = sortInfo.name || t('files.progress.minion')
    title.textContent = sortInfo.stopping ? t('files.progress.stopping-who', { who }) : t('files.progress.title', { who })
    stop.textContent = sortInfo.stopping ? t('files.progress.stopping') : t('files.progress.stop')
    stop.disabled = Boolean(sortInfo.stopping)
    for (const item of sortInfo.items) {
      let row = rows.get(item.name)
      if (!row) {
        const line = document.createElement('div')
        line.className = 'file'
        const name = document.createElement('span')
        name.className = 'file-name'
        name.textContent = item.name
        name.title = item.name
        const state = document.createElement('span')
        state.className = 'file-state'
        const why = document.createElement('span')
        why.className = 'file-reason'
        line.append(name, state, why)
        list.append(line)
        row = { line, state, why }
        rows.set(item.name, row)
      }
      row.line.className = `file file-${item.state}`
      row.state.textContent = item.state === 'moved' ? `← ${item.where}` : (STATE_WORDS[item.state] || '')
      row.why.textContent = (item.state === 'moved' || item.state === 'kept') ? (item.why || '') : ''
    }
    paintCounts()
  }

  /* ---- what the one-press sort did ------------------------------------- */

  function sortedStrip(where) {
    const strip = document.createElement('div')
    strip.className = 'files-inbox files-sorted'
    const top = document.createElement('div')
    top.className = 'files-inbox-top'
    const title = document.createElement('b')
    title.className = 'files-where'
    const moved = sortResult.moved
    const gone = sortResult.kind === 'discard'
    title.textContent = moved.length ? (gone ? t('files.sorted.removed', { n: moved.length }) : t('files.sorted.moved', { n: moved.length }))
      : (sortResult.undone ? t('files.sorted.all-back') : (gone ? t('files.sorted.none-removed') : t('files.sorted.none-moved')))
    top.append(title)
    const act = document.createElement('div')
    act.className = 'file-act files-sorted-act'
    if (moved.length > 1) {
      const all = document.createElement('button')
      all.type = 'button'
      all.className = 'file-undo'
      all.textContent = t('files.sorted.undo-all')
      all.addEventListener('click', async () => {
        all.disabled = true
        for (const item of [...sortResult.moved]) {
          if (await onUndo?.(item.token, null)) {
            sortResult.moved = sortResult.moved.filter((m) => m !== item)
            sortResult.undone += 1
          }
        }
        draw(where)
      })
      act.append(all)
    }
    const done = document.createElement('button')
    done.type = 'button'
    done.className = 'file-go'
    done.textContent = t('files.sorted.done')
    done.addEventListener('click', () => { onDismiss?.(sortResult?.done); sortResult = null; draw(where) })
    act.append(done)
    top.append(act)
    strip.append(top)

    for (const item of moved) {
      const line = document.createElement('div')
      line.className = 'file file-moved'
      const said = document.createElement('span')
      said.className = 'file-name'
      said.textContent = sortResult.kind === 'discard' ? item.from : `${item.from} → ${item.where}`
      said.title = said.textContent
      const back = document.createElement('button')
      back.type = 'button'
      back.className = 'file-undo'
      back.textContent = t('files.undo')
      back.addEventListener('click', async () => {
        back.disabled = true
        if (await onUndo?.(item.token, null)) {
          sortResult.moved = sortResult.moved.filter((m) => m !== item)
          sortResult.undone += 1
          draw(where)
        } else back.disabled = false
      })
      line.append(said, back)
      if (item.why) {
        const why = document.createElement('span')
        why.className = 'file-reason'
        why.textContent = item.why
        line.append(why)
      }
      strip.append(line)
    }
    if (sortResult.kind === 'discard' && moved.length) {
      const note = document.createElement('p')
      note.className = 'files-note'
      note.textContent = t('files.sorted.removed-note')
      strip.append(note)
    }
    if (sortResult.kept.length) {
      // One line per reason, not one run-on sentence per file (ten files failing the same
      // way read as one long unreadable error). Names are isolated so Latin ones keep the line's direction.
      const groups = new Map()
      for (const k of sortResult.kept) {
        const why = k.why || t('files.sorted.no-decision')
        if (!groups.has(why)) groups.set(why, [])
        groups.get(why).push(k.name)
      }
      const box = document.createElement('div')
      box.className = 'files-kept'
      const head = document.createElement('p')
      head.className = 'files-note'
      head.textContent = t('files.sorted.kept-head', { n: sortResult.kept.length })
      box.append(head)
      for (const [why, names] of groups) {
        const row = document.createElement('div')
        row.className = 'files-kept-row'
        const reason = document.createElement('span')
        reason.className = 'files-kept-why'
        reason.textContent = names.length > 1 ? `${why} (${names.length})` : why
        const list = document.createElement('span')
        list.className = 'files-kept-names'
        for (const name of names.slice(0, 3)) {
          const one = document.createElement('bdi')
          one.textContent = name
          list.append(one)
        }
        if (names.length > 3) {
          const more = document.createElement('span')
          more.textContent = t('files.sorted.more', { n: names.length - 3 })
          more.title = names.slice(3).join(' · ')
          list.append(more)
        }
        row.append(reason, list)
        box.append(row)
      }
      strip.append(box)
    }
    if (sortResult.stopped) {
      const halt = document.createElement('p')
      halt.className = 'files-note'
      halt.textContent = t('files.sorted.stopped-note')
      strip.append(halt)
    }
    if (sortResult.left) {
      const more = document.createElement('p')
      more.className = 'files-note'
      more.textContent = t('files.sorted.left', { n: sortResult.left })
      strip.append(more)
    }
    return strip
  }

  const at = { minion: '', folder: '' }

  return {
    el: root,

    get level() { return level },
    get isSorting() { return sorting },
    get hasResult() { return Boolean(sortResult) },
    get folder() { return folder },

    /* Who is being looked at. A thumbnail fetches the file itself and is
       authorised by the panel's cookie, so there is nothing to hand it. */
    seat(minionId) {
      if (minionId === at.minion) return
      if (at.minion) { remember(); stash(at.minion) }
      clearInterval(sortTimer)
      progressEl = null
      unstash(minionId)
      at.minion = minionId
      // Nothing of the last minion stays on screen while this one's listing loads.
      body.replaceChildren()
      note.textContent = ''
      if (tree || waiting.length || sorting || sortResult) draw(at)
    },

    /* The inbox listing. */
    fill(data) {
      waiting = data?.waiting || []
      destinations = data?.folders || []
      inboxName = data?.inbox || ''
      limits = { max_mb: data?.max_mb || 50, allow: data?.allow || [] }
      where.textContent = at.minion ? t('files.title') : ''
      if (level === 'root') draw(at)
    },

    /* Their folders and how much is in each.

       It does not send them back to the top. This is called again every time a
       turn ends, and being thrown out of a folder -- or out of a file the user was
       reading -- because the minion finished talking is the panel undoing theirs
       navigation for them. */
    setTree(data) {
      tree = data
      if (level === 'root') draw(at)
    },

    /* One file, and its text. `why` is shown instead when there is none. */
    setView(item, text, why, busy = false) {
      viewing = { item, text, why, busy }
      level = 'view'
      scrolled.view = 0
      draw(at)
    },

    /* One folder's contents. */
    setFolder(name, data) {
      folder = name
      inside = data
      level = 'inside'
      scrolled.inside = 0
      draw(at)
    },

    limits: () => limits,

    /* The one-press sort: deciding now, and what it did. */
    sorting(on, info = {}) {
      sorting = Boolean(on)
      if (on) {
        sortResult = null
        const names = info.names?.length ? info.names : waiting.map((w) => w.name)
        sortInfo = { name: info.name || '', since: info.since || Date.now(), stopping: Boolean(info.stopping),
                     items: info.items?.length ? info.items : names.map((name) => ({ name, state: 'waiting' })) }
        level = 'root'
      } else {
        clearInterval(sortTimer)
        progressEl = null
      }
      draw(at)
    },
    /* A new reading of the sort from the server: rows change where they stand, nothing is rebuilt. */
    sortProgress(state) {
      if (!sorting) return this.sorting(true, state)
      sortInfo = { ...sortInfo, name: state.name || sortInfo.name, since: state.since || sortInfo.since,
                   stopping: Boolean(state.stopping) || sortInfo.stopping,
                   items: state.items?.length ? state.items : sortInfo.items }
      if (progressEl?.strip.isConnected) paintProgress()
      else if (level === 'root') draw(at)
    },
    stoppingSort() {
      if (!sortInfo) return
      sortInfo.stopping = true
      if (progressEl?.strip.isConnected) paintProgress()
    },
    sorted(result) {
      sorting = false
      clearInterval(sortTimer)
      progressEl = null
      const kind = result?.kind || 'sort'
      // Removing one file and then the rest is one clean-up: keep the first undo on screen too.
      if (kind === 'discard' && sortResult?.kind === 'discard') {
        sortResult.moved = [...sortResult.moved, ...(result?.moved || [])]
        sortResult.kept = [...sortResult.kept, ...(result?.kept || [])]
      } else {
        sortResult = { kind, moved: result?.moved || [], kept: result?.kept || [], left: result?.left || 0, undone: 0,
                       done: result?.done || null, stopped: Boolean(result?.stopped) }
      }
      level = 'root'
      draw(at)
    },

    /* The row exists before the bytes do. Reserving its place is what stops
       the list jumping under their hand when the upload lands. */
    starting(name, who) {
      const own = pendingOf(who)
      const line = document.createElement('div')
      line.className = 'file file-going'
      const label = document.createElement('span')
      label.className = 'file-name'
      label.textContent = name
      const bar = document.createElement('span')
      bar.className = 'file-bar'
      const fill = document.createElement('span')
      bar.append(fill)
      line.append(label, bar)
      line._fill = fill
      own.set(name, line)
      if (own === pending && level === 'root') draw(at)
      return line
    },

    /* Per file, not one spinner for all of them: two files at once are two
       different questions about how long is left. */
    progress(name, done, total, who) {
      const line = pendingOf(who).get(name)
      if (line && total) line._fill.style.width = `${Math.round((done / total) * 100)}%`
    },

    failed(name, why, who) {
      const own = pendingOf(who)
      const line = own.get(name)
      if (!line) return
      line.className = 'file file-bad'
      line.replaceChildren()
      const label = document.createElement('span')
      label.className = 'file-name'
      label.textContent = name
      const said = document.createElement('span')
      said.className = 'file-why'
      said.textContent = why
      const drop = document.createElement('button')
      drop.type = 'button'
      drop.className = 'file-undo'
      drop.textContent = t('files.failed.ok')
      drop.addEventListener('click', () => { own.delete(name); line.remove() })
      line.append(label, said, drop)
    },

    settled(name, who) { pendingOf(who).delete(name) },

    /* A row that has just moved. It says where it went and offers the way back
       for as long as the offer is true, then settles into a plain line. */
    moved(line, item, token) {
      line.classList.add('file-moved')
      line.replaceChildren()
      const said = document.createElement('span')
      said.className = 'file-name'
      said.textContent = `${item.name} → ${item.where}`
      const back = document.createElement('button')
      back.type = 'button'
      back.className = 'file-undo'
      back.textContent = t('files.undo')
      back.addEventListener('click', () => onUndo?.(token, line))
      line.append(said, back)
      setTimeout(() => { back.remove(); line.classList.add('file-settled') }, UNDO_MS)
    },
  }
}
