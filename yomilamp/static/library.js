import { applyTheme, forgetPosition, getPosition } from './settings.js'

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

const show = async () => {
  const r = await fetch('/api/books')
  if (!r.ok) return say(await problem(r), true)
  const books = await r.json()
  // The last book read comes first.
  books.sort((a, b) => (getPosition(b.id)?.time ?? 0) - (getPosition(a.id)?.time ?? 0))
  list.replaceChildren(...books.map(card))
  if (!books.length) say('No books yet. Add a DRM-free EPUB.')
}

file.onchange = async () => {
  const chosen = file.files[0]
  if (!chosen) return
  file.disabled = true
  say(`Importing ${chosen.name}. This can take up to a minute.`)
  try {
    const r = await fetch('/api/books', { method: 'POST', body: chosen })
    if (!r.ok) throw new Error(await problem(r))
    say('Added.')
    await show()
  } catch (e) {
    say(e.message, true)
  } finally {
    file.disabled = false
    file.value = ''
  }
}

applyTheme()
show().catch(() => say('The server does not answer.', true))
