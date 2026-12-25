import { bookFile, canDownload, download, downloads, removeDownload } from './offline.js'
import { applyTheme, read, write } from './settings.js'
import { forgetPosition, getPosition, load, setWords, wordsWith } from './state.js'

const list = document.getElementById('books'), file = document.getElementById('file'), status = document.getElementById('status')
const el = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e }
const say = (text, error = false) => { status.textContent = text; status.classList.toggle('error', error) }
const problem = async r => (await r.json().catch(() => null))?.detail ?? `The server answered with error ${r.status}.`

const downloadButton = (book, here, online) => {
  const button = el('button', { className: 'download', textContent: here ? '✓ On this device' : 'Download', disabled: !here && !online })
  button.setAttribute('aria-label', `${button.textContent}: ${book.title}`)
  button.onclick = async () => {
    if (here && !confirm(`Remove “${book.title}” from this device? It stays on the server.`)) return
    button.disabled = true
    if (!here) button.textContent = 'Downloading…'
    try {
      await (here ? removeDownload(book.id) : download(book))
    } catch {
      say(`“${book.title}” was not downloaded. Check the connection and the free space.`, true)
    }
    button.replaceWith(downloadButton(book, book.id in await downloads(), online))
  }
  return button
}

// --- translation ---

const dialog = document.getElementById('translate'), kind = document.getElementById('kind'), amount = document.getElementById('amount'), begin = document.getElementById('start')
const dollars = n => n < 0.01 ? 'less than $0.01' : `$${n.toFixed(2)}`
let chosen

const showEstimate = async () => {
  const line = document.getElementById('estimate'), asked = `${chosen.id} ${kind.value} ${amount.value}`
  begin.disabled = true
  line.textContent = 'Estimating the cost…'
  const r = await fetch(`/api/books/${chosen.id}/translate?notes=${kind.value === 'notes'}${amount.value && `&limit=${amount.value}`}`).catch(() => null)
  if (asked !== `${chosen.id} ${kind.value} ${amount.value}`) return // the reader changed the choice
  if (!r?.ok) { line.textContent = r ? await problem(r) : 'The server does not answer.'; return }
  const { sentences, low, high, measured } = await r.json()
  line.textContent = !sentences ? 'Every sentence has a translation.'
    : low == null ? `${sentences.toLocaleString()} sentences. The price of this model is not known.`
    : `${sentences.toLocaleString()} sentences, ` + (measured ? `about ${dollars(low)}, from the last job.` : `about ${dollars(low)} to ${dollars(high)}. This is a rough guess until a first job is measured.`)
  begin.disabled = !sentences || chosen.translation.active
}
kind.onchange = amount.onchange = showEstimate
begin.onclick = async e => {
  e.preventDefault()
  begin.disabled = true
  const r = await fetch(`/api/books/${chosen.id}/translate`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ notes: kind.value === 'notes', limit: +amount.value || null }),
  }).catch(() => null)
  dialog.close()
  await show()
  if (!r?.ok) say(r ? await problem(r) : 'The server does not answer.', true)
}

const translateButton = (book, online) => {
  const { done, total, state, active, message, cost } = book.translation ?? { done: 0, total: 0 }
  const button = el('button', { className: 'translate', disabled: !online, textContent:
    active ? 'Translating…' : state === 'failed' ? 'Translation failed' : done ? `${Math.max(1, Math.floor(done / total * 100))}% translated` : 'Translate' })
  button.setAttribute('aria-label', `${button.textContent}: ${book.title}`)
  button.onclick = () => {
    chosen = book
    document.getElementById('translate-title').textContent = book.title
    document.getElementById('progress').textContent = [`${done.toLocaleString()} of ${total.toLocaleString()} sentences have a translation.`,
      active && 'Claude is translating now.', message, cost && `The last job cost about ${dollars(cost)}.`].filter(Boolean).join(' ')
    document.getElementById('export-file').href = `/api/books/${book.id}/translations.md`
    dialog.showModal()
    showEstimate()
  }
  return button
}

const covers = new Map() // the covers from this device, so that they do not flicker when the list is drawn again
const card = (book, here, online) => {
  const place = getPosition(book.id)
  const known = here && covers.get(book.id)
  const cover = known || (book.cover
    ? el('img', { className: 'cover', alt: '', loading: 'lazy' })
    : el('div', { className: 'cover', lang: 'ja', textContent: book.title }))
  if (book.cover && here && !known) {
    covers.set(book.id, cover)
    bookFile(book.id, '/cover').then(r => r.blob()).then(b => { cover.src = URL.createObjectURL(b) })
  } else if (book.cover && !here) cover.src = `/api/books/${book.id}/cover`
  const link = el('a', {}, cover,
    el('div', { className: 'title', lang: 'ja', textContent: book.title }),
    el('div', { className: 'meta', lang: 'ja', textContent: book.author }))
  if (here || online) link.href = `/read/${book.id}`
  if (place) {
    const percent = Math.round(place.fraction * 100)
    const bar = el('progress', { max: 100, value: percent })
    bar.setAttribute('aria-label', 'Progress')
    link.append(bar, el('div', { className: 'meta', textContent: `${percent}% read` }))
  }
  const remove = el('button', { className: 'delete', textContent: '✕', disabled: !online, onclick: async () => {
    if (!confirm(`Delete “${book.title}” from the server?`)) return
    const r = await fetch(`/api/books/${book.id}`, { method: 'DELETE' }).catch(() => null)
    if (!r?.ok) return say(r ? await problem(r) : 'The server does not answer.', true)
    forgetPosition(book.id)
    show()
  } })
  remove.setAttribute('aria-label', `Delete ${book.title}`)
  return el('li', { className: here || online ? '' : 'away' }, link, remove, translateButton(book, online), ...(canDownload ? [downloadButton(book, here, online)] : []))
}

const guesses = document.getElementById('guesses')
const showWords = () => {
  const [known, learning, probable] = ['known', 'learning', 'probable'].map(wordsWith)
  document.getElementById('count').textContent = `${known.length.toLocaleString()} known, ${learning.length.toLocaleString()} learning.`
  document.getElementById('export').hidden = !learning.length
  guesses.hidden = !probable.length
  guesses.querySelector('summary').textContent = `${probable.length.toLocaleString()} probably known`
  guesses.querySelector('ul').replaceChildren(...probable.map(lemma => {
    const button = el('button', { textContent: lemma, onclick: () => { setWords([lemma], 'unknown'); showWords() } })
    button.setAttribute('aria-label', `${lemma}: not known`)
    return el('li', {}, button)
  }))
}
const decide = (status, question) => () => {
  const lemmas = wordsWith('probable')
  if (!confirm(question(lemmas.length))) return
  setWords(lemmas, status)
  showWords()
}
document.getElementById('all-known').onclick = decide('known', n => `Mark all ${n} words as known?`)
document.getElementById('none-known').onclick = decide('unknown', n => `Set all ${n} words back to unknown?`)

// Draw the books, and return the downloaded ones.
const draw = async (books, online) => {
  const kept = await downloads()
  // The last book read comes first.
  books.sort((a, b) => (getPosition(b.id)?.time ?? 0) - (getPosition(a.id)?.time ?? 0))
  list.replaceChildren(...books.map(book => card(book, book.id in kept, online)))
  showWords()
  return kept
}

let connected = false // whether the list shows an answer of the server
let latest, retry

// Get the books from the server. Until it answers, the list on the page stays.
const show = async () => {
  clearTimeout(retry)
  const attempt = latest = {}
  const synced = load()
  const r = await fetch('/api/books', { signal: AbortSignal.timeout(20000) }).catch(() => null)
  const books = r?.ok ? await r.json().catch(() => null) : null
  const reason = r && !r.ok && r.status !== 401 && await problem(r)
  if (books) await synced
  if (attempt !== latest) return // a newer attempt replaces this one
  if (!books) {
    if (connected) await draw(read('library', []), false)
    connected = false
    say(reason || 'No connection. The books on this device still open.', !!reason)
    if (r?.status === 401) status.replaceChildren(el('a', { className: 'button', href: '/login', textContent: 'Enter the password' }))
    // The browser does not report when only the way to the server comes back, such as a VPN.
    else if (!document.hidden) retry = setTimeout(show, 15000)
    return
  }
  connected = true
  write('library', books)
  const kept = await draw(books, true)
  say(books.length ? '' : 'No books yet. Add a DRM-free EPUB.')
  // Follow the server: drop deleted books, and replace books that were imported again.
  for (const [id, old] of Object.entries(kept)) {
    const book = books.find(b => b.id === id)
    if (!book) await removeDownload(id)
    else if (book.version !== old.version) await download(book).catch(console.error) // the old copy still works
  }
}

const upload = (input, path, done) => { // path can be a function, for a path that depends on the open dialog
  input.onchange = async () => {
    const chosen = input.files[0]
    if (!chosen) return
    const url = typeof path === 'function' ? path() : path
    dialog.close()
    input.disabled = true
    say(`Importing ${chosen.name}. This can take up to a minute.`)
    try {
      const r = await fetch(url, { method: 'POST', body: chosen })
      if (!r.ok) throw new Error(await problem(r))
      const result = await r.json()
      await show()
      say(done(result))
    } catch (e) {
      say(e.message, true)
    } finally {
      input.disabled = false
      input.value = ''
    }
  }
}
upload(file, '/api/books', () => 'Added.')
upload(document.getElementById('list'), '/api/words/import', r =>
  `${r.added} words marked as known.` + (r.skipped ? ` ${r.skipped} lines had no word from the dictionary.` : ''))
upload(document.getElementById('import-file'), () => `/api/books/${chosen.id}/translations.md`, r =>
  `${r.saved} translations imported.` + (r.unchanged ? ` ${r.unchanged} were the same as before.` : '')
  + (r.problems.length ? ` ${r.problems.length} problems. The first is in ${r.problems[0].sentence}: ${r.problems[0].reason}` : ''))

// The browser may show an old copy of this page after "back".
addEventListener('online', () => show())
addEventListener('pageshow', e => { if (e.persisted) show() })
document.addEventListener('visibilitychange', () => {
  if (document.hidden) clearTimeout(retry)
  else if (!connected) show()
})

applyTheme()
say('Connecting…')
draw(read('library', []), false).then(show).catch(() => say('The server does not answer.', true))
