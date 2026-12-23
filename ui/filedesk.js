/* The files tab's side of the page: it asks the server and hands the answers to the tab (files.js).

   Kept apart from app.js, the way the notebook itself is: sorting, uploading and reading a file
   live in one place.

   The server's refusals are sentences, not codes: "the file is larger than 50 MB" tells them what to do about
   it and "400" does not. So anything that can be refused for a reason reads the body itself (post). */
import { t } from './i18n.js'

/* book: () => the notebook -- asked for at the moment of use, because the notebook is made with these
   handlers in hand. api: the page's GET that throws on a refusal. seat: the page's session. show:
   (text, isError) the page's own line. nameOf: a minion's name, for the waiting screen. */
export function makeFileDesk({ book, api, seat, show, nameOf }) {
  const post = async (path, body) => {
    await seat()
    return fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  }
  // What a 404 from a route this page knows about means: the panel process predates it.
  const RESTART = t('app.restart')
  async function said(res, fallback) {
    try { return (await res.json()).error || fallback } catch { return fallback }
  }

  /* A sort that outlived the page that started it (a reload, or another window). The server says
     whether one is running; while it is, the files tab is the waiting screen, and when it lands the
     tab shows what happened -- the same as if this page had started it. */
  const sortWatch = new Set()
  const sortPosting = new Set()      // this page's own request is still out: its answer shows the result
  async function watchSort(minionId) {
    if (sortWatch.has(minionId)) return
    sortWatch.add(minionId)
    try {
      for (;;) {
        let state
        try { state = await api(`/api/file-sort?minion=${encodeURIComponent(minionId)}`) } catch { return }
        if (book().minion !== minionId) return
        if (!state.running && sortPosting.has(minionId)) {
          // Not started on the server yet, or just finished and the answer is on its way: wait for it.
          await new Promise((resolve) => setTimeout(resolve, 400))
          continue
        }
        if (!state.running && !book().files.isSorting) return
        if (!state.running) {
          const last = state.last
          if (last && !last.error) book().files.sorted({ ...last, done: state.done })
          else {
            book().files.sorting(false)
            if (last?.error) show(last.error, true)
          }
          await fillFiles(minionId)
          return
        }
        book().files.sortProgress({ ...state, name: state.name || nameOf(minionId) })
        await new Promise((resolve) => setTimeout(resolve, 1000))
      }
    } finally {
      sortWatch.delete(minionId)
    }
  }

  async function fillFiles(minionId) {
    book().files.seat(minionId)
    // Is a sort already deciding for this minion? Then the waiting screen, not a stale inbox.
    // Asked every time, not only when the tab thinks nothing is running: a minion switched away from
    // mid-sort comes back with its progress screen stashed, and the sort may have ended meanwhile.
    // Back on a minion whose sort this page started and is still waiting for: the watch that followed it
    // stopped when the user switched away, so follow it again.
    if (!sortWatch.has(minionId) && sortPosting.has(minionId)) watchSort(minionId)
    else if (!sortWatch.has(minionId)) {
      api(`/api/file-sort?minion=${encodeURIComponent(minionId)}`)
        .then((state) => {
          if (book().minion !== minionId) return
          if (state?.running) return watchSort(minionId)
          if (book().files.isSorting) {
            if (state?.last && !state.last.error) book().files.sorted({ ...state.last, done: state.done })
            else book().files.sorting(false)
            return
          }
          // A sort or a removal that finished recently and was not closed with: show it again,
          // so its undo buttons are not lost to a reload.
          const last = state?.last
          let seen = null
          try { seen = sessionStorage.getItem(`files-op-seen:${minionId}`) } catch { /* none */ }
          const recent = state?.done && Date.now() - state.done < 30 * 60 * 1000
          if (last && !last.error && recent && String(state.done) !== seen && !book().files.hasResult
              && (last.moved?.length || last.kept?.length)) {
            book().files.sorted({ ...last, done: state.done })
          }
        })
        .catch(() => {})
    }
    try {
      // Both at once: the inbox is what arrived and the tree is what the user has,
      // and the tab shows them together. Two round trips in sequence would put
      // their own folders on screen a beat after an empty header.
      const [waiting, tree] = await Promise.all([
        api(`/api/files?minion=${encodeURIComponent(minionId)}`),
        api(`/api/tree?minion=${encodeURIComponent(minionId)}`),
      ])
      book().files.setTree(tree)
      book().fillFiles(waiting)
    } catch {
      show(t('app.files.loadFailed'), true)
    }
  }

  /* XHR rather than fetch, for one reason: fetch cannot say how much of an
     upload has gone. A bar that is really a spinner is a lie about a 50MB file,
     and the rule for this tab is a bar per file rather than one for all of
     them -- two files at once are two different questions about how long is
     left. */
  async function send(file, minionId) {
    await seat()
    const view = book().files
    // Every call names the minion: the upload keeps going if the user switches, and its row is that minion's.
    view.starting(file.name, minionId)
    return new Promise((resolve) => {
      const xhr = new XMLHttpRequest()
      xhr.open('POST', `/api/upload?minion=${encodeURIComponent(minionId)}`
                     + `&name=${encodeURIComponent(file.name)}`)
      xhr.upload.onprogress = (event) => view.progress(file.name, event.loaded, event.total, minionId)
      xhr.onload = () => {
        if (xhr.status === 200) { view.settled(file.name, minionId); return resolve(true) }
        let why = t('app.upload.failed')
        try { why = JSON.parse(xhr.responseText).error || why } catch { /* not json */ }
        view.failed(file.name, why, minionId)
        resolve(false)
      }
      xhr.onerror = () => { view.failed(file.name, t('app.upload.disconnected'), minionId); resolve(false) }
      xhr.send(file)
    })
  }

  /* One at a time. Ten parallel uploads share one disk and one socket, finish no
     sooner, and make every bar wrong at once. */
  async function upload(list, minionId) {
    if (!list.length || !minionId) return
    let landed = false
    for (const file of list) landed = (await send(file, minionId)) || landed
    // Only redraw the tab if it is still this minion's; otherwise it reloads when the user comes back.
    if (landed && book().minion === minionId) await fillFiles(minionId)
  }

  /* Extraction that outlived the page that asked for it: follow it, then show the file with its text. */
  const extractWatch = new Set()
  async function watchExtract(minionId, folder, name) {
    const key = `${minionId}\u0000${folder}\u0000${name}`
    if (extractWatch.has(key)) return
    extractWatch.add(key)
    try {
      for (;;) {
        let state
        try {
          state = await api(`/api/extract?minion=${encodeURIComponent(minionId)}&folder=${encodeURIComponent(folder)}`
                            + `&name=${encodeURIComponent(name)}`)
        } catch { return }
        if (!state.running) {
          if (state.last?.error) show(state.last.error, true)
          if (book().minion !== minionId || book().files.folder !== folder) return
          const listing = await api(`/api/browse?minion=${encodeURIComponent(minionId)}&folder=${encodeURIComponent(folder)}`)
          const item = (listing.items || []).find((i) => i.name === name)
          if (item && book().files.level === 'view') { book().files.setFolder(folder, listing); await openFile(folder, item) }
          return
        }
        await new Promise((resolve) => setTimeout(resolve, 1500))
      }
    } finally {
      extractWatch.delete(key)
    }
  }

  /* One file, and what it says. The text is a plain file beside the original,
     so it comes back over the same route the file itself does. */
  async function openFile(folder, item) {
    if (!item.text) {
      book().files.setView(item, null)
      // Being read right now? Then say so and follow it, rather than offering a second run.
      try {
        const state = await api(`/api/extract?minion=${encodeURIComponent(book().minion)}&folder=${encodeURIComponent(folder)}`
                                + `&name=${encodeURIComponent(item.name)}`)
        if (state.running) {
          book().files.setView(item, null, t('app.extract.running'), true)
          watchExtract(book().minion, folder, item.name)
        }
      } catch { /* the plain view stands */ }
      return
    }
    try {
      const said = await fetch(`/api/file?minion=${encodeURIComponent(book().minion)}`
        + `&folder=${encodeURIComponent(folder)}`
        + `&name=${encodeURIComponent(item.name + '.md')}`)
      if (!said.ok) return book().files.setView(item, null, t('app.extract.readFailed'))
      const body = await said.text()
      // The header comments say where the text came from and are for the file,
      // not for them: the text starts after them.
      book().files.setView(item, body.replace(/^(<!--[\s\S]*?-->\s*)+/, '').trim())
    } catch {
      book().files.setView(item, null, t('app.server.unreachable'))
    }
  }

  // The tab's own presses, handed to makeNotebook as they are.
  const handlers = {
    // Opening a file means reading what it says, not looking at a picture of
    // it. The text is a plain file beside the original, so it comes back over
    // the same route the file itself does.
    onOpen: (folder, item) => openFile(folder, item),
    onExtract: async (folder, name) => {
      try {
        const res = await post('/api/extract', { minion: book().minion, folder, name })
        // Already being read -- from before a reload, or another window. Wait for that run.
        if (res.status === 429) return watchExtract(book().minion, folder, name)
        const data = await res.json()
        if (!res.ok) {
          // A scan is not a failure. It is a file that needs a step we have not
          // built yet, and saying so is more use than "I couldn't".
          // Stays on the file. Being bounced to the top of the tab for saying
          // "this one is a scan" would lose their place to tell them something the user
          // already suspected.
          show(data.error || t('app.extract.failed'), true)
          return
        }
        show(t('app.extract.done', { count: data.chars || 0 }), false)
        // Back to the same file, now with its text, rather than to the top of
        // the tab. The user asked one file a question; the answer belongs where the user
        // asked it.
        const listing = await api(`/api/browse?minion=${encodeURIComponent(book().minion)}`
                                + `&folder=${encodeURIComponent(folder)}`)
        book().files.setFolder(folder, listing)
        const item = (listing.items || []).find((i) => i.name === name)
        if (item) await openFile(folder, item)
      } catch { show(t('app.server.unreachable'), true) }
    },
    onFolder: async (path) => {
      try {
        const data = await api(`/api/browse?minion=${encodeURIComponent(book().minion)}`
                             + `&folder=${encodeURIComponent(path)}`)
        book().files.setFolder(path, data)
      } catch { show(t('app.folder.failed'), true) }
    },
    // Opened in a tab rather than read into the panel: a PDF, an image and a
    // recording each already have something that knows how to show them, and
    // the panel is 380px wide. Server-side it is inline with its real type and
    // nosniff, so the tab renders it instead of downloading it.
    onFile: (folder, name) => {
      window.open(`/api/file?minion=${encodeURIComponent(book().minion)}`
                + `&folder=${encodeURIComponent(folder)}`
                + `&name=${encodeURIComponent(name)}`, '_blank', 'noopener')
    },
    onMove: async (name, to, line) => {
      const who = book().minion
      try {
        const res = await post('/api/file-move', { minion: who, name, to })
        if (!res.ok) return show(await said(res, t('app.file.moveFailed')), true)
        const item = await res.json()
        book().files.moved(line, item, item.token)
      } catch { show(t('app.server.unreachable'), true) }
    },
    // Returns whether it went back, so the sorted list can drop the line it came from.
    onUndo: async (id, line) => {
      try {
        const res = await post('/api/file-undo', { token: id })
        if (!res.ok) { show(await said(res, t('app.file.undoFailed')), true); return false }
        line?.remove()
        await fillFiles(book().minion)
        return true
      } catch { show(t('app.server.unreachable'), true); return false }
    },
    // Take files back out of the inbox, one or all. Not deleted: into the inbox's hidden
    //.removed folder, each with its undo in the same list the sort uses.
    onDiscard: async (names) => {
      const who = book().minion
      try {
        const res = await post('/api/file-discard', { minion: who, names })
        if (!res.ok) {
          await fillFiles(who)
          return show(res.status === 404 ? RESTART : await said(res, t('app.file.discardFailed')), true)
        }
        const data = await res.json()
        if (book().minion !== who) return
        book().files.sorted({ kind: 'discard',
          moved: (data.removed || []).map((r) => ({ ...r, from: r.name })),
          kept: (data.failed || []), left: 0 })
        await fillFiles(who)
      } catch {
        show(t('app.server.unreachable'), true)
      }
    },
    onDismiss: (done) => {
      try { if (done) sessionStorage.setItem(`files-op-seen:${book().minion}`, String(done)) } catch { /* shown again after a reload */ }
    },
    // many files at once, and the minion decides where each goes with one press. The
    // server asks the minion (sorter.py) and moves only into their own folders; the request runs, the
    // tab follows the server's per-file progress while it does, and shows every move with its way back.
    onSortAll: async () => {
      const who = book().minion
      book().files.sorting(true, { name: nameOf(who) })
      sortPosting.add(who)
      watchSort(who)
      let res
      try {
        res = await post('/api/file-sort', { minion: who })
      } catch {
        sortPosting.delete(who)
        book().files.sorting(false)
        return show(t('app.server.unreachable'), true)
      }
      sortPosting.delete(who)
      if (res.status === 429) {
        const body = await res.json().catch(() => ({}))
        // Already sorting this minion -- from before a reload, or another window: the watch shows that one.
        if (body.running) return
        // Too many minions sorting at once: say so, instead of a waiting screen that quietly goes away.
        book().files.sorting(false)
        return show(body.error || t('app.sort.busy'), true)
      }
      if (!res.ok) {
        book().files.sorting(false)
        // A 404 here is not "no files": it is a panel still running the code from before the
        // route existed. Say what to do about it.
        return show(res.status === 404 ? RESTART : await said(res, t('app.sort.failed')), true)
      }
      const result = await res.json()
      if (book().minion !== who) return
      book().files.sorted(result)
      await fillFiles(who)
    },
    onStopSort: async () => {
      const who = book().minion
      book().files.stoppingSort()
      try {
        const res = await post('/api/file-sort-stop', { minion: who })
        if (res.status === 404) show(RESTART, true)
      } catch { show(t('app.server.unreachable'), true) }
    },
  }

  return { handlers, fillFiles, upload, openFile }
}
