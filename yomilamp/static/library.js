import { applyTheme } from './settings.js'
import { forgetPosition, getPosition, load, setWords, wordsWith } from './state.js'

const list = document.getElementById('books'), file = document.getElementById('file'), status = document.getElementById('status')
const el = (tag, props = {}, ...children) => { const e = Object.assign(document.createElement(tag), props); e.append(...children); return e }
const say = (text, error = false) => { status.textContent = text; status.classList.toggle('error', error) }
const problem = async r => (await r.json().catch(() => null))?.detail ?? `The server answered with error ${r.status}.`

const card = book => {
  const place = getPosition(book.id)
  const cover = book.cover
    ? el('img', { className: 'cover', src: `/api/books/${book.id}/cover`, alt: '', loading: 'lazy' })
    : el('div', { className: 'cover', lang: 'ja', textContent: book.title })
  const link = el('a', { href: `/read/${book.id}` }, cover,
    el('div', { className: 'title', lang: 'ja', textContent: book.title }),
    el('div', { className: 'meta', lang: 'ja', textContent: book.author }))
  if (place) {
    const percent = Math.round(place.fraction * 100)
    const bar = el('progress', { max: 100, value: percent })
    bar.setAttribute('aria-label', 'Progress')
    link.append(bar, el('div', { className: 'meta', textContent: `${percent}% read` }))
  }
  const remove = el('button', { className: 'delete', textContent: '✕', onclick: async () => {
    if (!confirm(`Delete “${book.title}” from the server?`)) return
    const r = await fetch(`/api/books/${book.id}`, { method: 'DELETE' })
    if (!r.ok) return say(await problem(r), true)
    forgetPosition(book.id)
    show()
  } })
  remove.setAttribute('aria-label', `Delete ${book.title}`)
  return el('li', {}, link, remove)
}

const guesses = document.getElementById('guesses')
const showWords = () => {
  const [known, learning, probable] = ['known', 'learning', 'probable'].map(wordsWith)
  document.getElementById('count').textContent = `${known.length.toLocaleString()} known, ${learning.length.toLocaleString()} learning.`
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

const show = async () => {
  const [r] = await Promise.all([fetch('/api/books'), load()])
  if (!r.ok) return say(await problem(r), true)
  const books = await r.json()
  // The last book read comes first.
  books.sort((a, b) => (getPosition(b.id)?.time ?? 0) - (getPosition(a.id)?.time ?? 0))
  list.replaceChildren(...books.map(card))
  if (!books.length) say('No books yet. Add a DRM-free EPUB.')
  showWords()
}

const upload = (input, path, done) => {
  input.onchange = async () => {
    const chosen = input.files[0]
    if (!chosen) return
    input.disabled = true
    say(`Importing ${chosen.name}. This can take up to a minute.`)
    try {
      const r = await fetch(path, { method: 'POST', body: chosen })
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

// The browser may show an old copy of this page after "back".
addEventListener('pageshow', e => { if (e.persisted) show() })

applyTheme()
show().catch(() => say('The server does not answer.', true))
