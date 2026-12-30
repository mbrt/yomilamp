import { makeBook } from '/vendor/foliate-js/view.js'
import { bookFile } from './offline.js'
import { showSentence, showWord } from './popup.js'
import { applyTheme, saveSettings, settings } from './settings.js'
import { getPosition, load, lookUp, readPage, setPosition, setWords, statusOf } from './state.js'

const $ = id => document.getElementById(id)
const id = location.pathname.split('/').pop()
const sheet = $('sheet'), bars = [$('top'), $('controls')]
let view, lexicon, translations, marked, place, current, context, sentence, german

const dark = () => settings.theme === 'dark' || settings.theme === 'auto' && matchMedia('(prefers-color-scheme: dark)').matches

const styles = () => `
  html, body, body * { writing-mode: horizontal-tb !important; text-combine-upright: none !important }
  html { color-scheme: ${dark() ? 'dark' : 'light'}; background: none !important; color: ${dark() ? '#dcd8cc' : '#23211b'} !important;
    font-size: ${settings.textSize}px !important; max-height: none !important; -webkit-text-size-adjust: none }
  body { background: none !important; font-size: 1rem !important }
  /* A side margin in a vertical book is a gap between lines or chapters. */
  body *:not(img, svg, svg *) { margin-inline: 0 !important; padding-inline: 0 !important; max-height: none !important; color: inherit !important; background-color: transparent !important }
  p, li, blockquote { line-height: ${german ? 1.6 : 2.1} !important; text-align: start !important }
  img, svg { max-width: 100% !important; height: auto }
  .yl-continued { text-indent: 0 !important }
  rt { font-size: .5em; user-select: none; -webkit-user-select: none }
  ${settings.furigana === 'unknown' ? '.yl-known ruby.yl-gen > rt { display: none !important }' : ''}
  ${settings.furigana === 'book' ? 'ruby.yl-gen > rt { display: none !important }' : ''}
  ${settings.furigana === 'none' ? 'rt { display: none !important }' : ''}
  .yl-learning { text-decoration: underline dotted ${dark() ? '#f0b849' : '#8a5a00'}; text-underline-offset: .25em }
  [data-o] { cursor: pointer; -webkit-tap-highlight-color: transparent }
  ::highlight(yl-sentence) { background-color: ${dark() ? '#38321f' : '#f3e6c2'} }
  ::highlight(yl-word) { background-color: ${dark() ? '#6a4f0e' : '#ffdf8a'} }`

// --- popup ---

const closeSheet = () => {
  sheet.hidden = true
  marked?.defaultView?.CSS.highlights?.delete('yl-word')
  marked?.defaultView?.CSS.highlights?.delete('yl-sentence')
  marked = null
}

// The whole sentence is marked while its translation is open.
const markSentence = () => {
  const { CSS, Highlight } = marked?.defaultView ?? {}
  if (!CSS?.highlights) return
  CSS.highlights.delete('yl-sentence')
  if (!sentence || !$('sentence').open) return
  const words = [...marked.querySelectorAll('[data-o]')].filter(e => +e.dataset.o >= sentence[0] && +e.dataset.o < sentence[1])
  if (!words.length) return
  const range = marked.createRange()
  range.setStartBefore(words[0])
  range.setEndAfter(words.at(-1))
  CSS.highlights.set('yl-sentence', new Highlight(range))
}
$('sentence').addEventListener('toggle', markSentence)

// Where the word starts. The prefix of a separated German verb belongs to the verb before it.
const startOf = el => +(el.dataset.v ?? el.dataset.o)

// A CSS class on the words would make Chrome lay out the whole part again.
const mark = (doc, from, to) => {
  const { CSS, Highlight } = doc.defaultView
  marked = doc
  if (!CSS.highlights) return
  const ranges = [...doc.querySelectorAll('[data-o]')].filter(e => startOf(e) >= from && startOf(e) < to).map(e => {
    const range = doc.createRange()
    range.selectNodeContents(e)
    return range
  })
  const highlight = new Highlight(...ranges)
  highlight.priority = 1 // above the sentence
  CSS.highlights.set('yl-word', highlight)
}

const openWord = (doc, el) => {
  const start = startOf(el), section = lexicon.parts[view.renderer.getContents()[0].index][0]
  current = lexicon.words[el.dataset.w].l
  const guessed = statusOf(current) === 'probable'
  lookUp(current)
  tapped.add(current)
  if (guessed) paint(doc, new Set([current])) // the furigana comes back
  showStatus()
  bars.forEach(b => { b.hidden = true })
  sheet.hidden = false
  sheet.classList.remove('top')
  showWord(lexicon.words[el.dataset.w], lexicon, (from, to, entries) => {
    mark(doc, start + from, start + to)
    context = { book: id, section, begin: start + from, end: start + to, entries }
  })
  sentence = translations[section]?.find(([from, to]) => from <= start && start < to)
  showSentence(sentence, lexicon.words[el.dataset.w], start)
  $('sentence').hidden = german && !sentence?.[2] // the library page cannot translate German books yet
  markSentence()
  // The sheet never covers the tapped line, also when a kanji makes it higher. CSS limits it to 48% of the screen.
  const box = el.getBoundingClientRect(), frame = doc.defaultView.frameElement.getBoundingClientRect()
  sheet.classList.toggle('top', frame.top + box.bottom > innerHeight * .52 - 8)
}

const onEmptyClick = () => {
  if (!sheet.hidden) return closeSheet()
  bars.forEach(b => { b.hidden = !b.hidden })
}

const onClick = (doc, e) => {
  if (e.target.closest('a[href]') || !doc.getSelection().isCollapsed) return
  const el = e.target.closest('[data-o]') ?? e.target.closest('ruby')?.querySelector('[data-o]')
  if (el) return openWord(doc, el)
  onEmptyClick()
}

// --- word status ---

const lemmaOf = el => lexicon.words[el.dataset.w].l
const paint = (doc, lemmas) => doc.querySelectorAll('[data-w]').forEach(el => {
  const lemma = lemmaOf(el)
  if (lemmas && !lemmas.has(lemma)) return
  const status = statusOf(lemma)
  el.classList.toggle('yl-known', status === 'known' || status === 'probable')
  el.classList.toggle('yl-learning', status === 'learning')
})
const change = (lemmas, status, where) => {
  setWords(lemmas, status, where)
  paint(view.renderer.getContents()[0].doc, new Set(lemmas))
}

const showStatus = () => {
  $('lemma').textContent = current.replace(/^de:/, '')
  for (const b of $('status').querySelectorAll('button')) b.setAttribute('aria-pressed', b.value === statusOf(current))
}
$('status').onclick = e => {
  if (!e.target.value) return
  change([current], e.target.value, e.target.value === 'learning' ? context : undefined)
  showStatus()
}

let toastTimer
const toast = (text, undo) => {
  $('toast').hidden = false
  $('toast').firstElementChild.textContent = text
  const button = $('toast').lastElementChild
  button.hidden = !undo
  button.onclick = () => { undo(); $('toast').hidden = true }
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { $('toast').hidden = true }, 8000)
}

const onPage = () => {
  const { doc } = view.renderer.getContents()[0]
  const frame = doc.defaultView.frameElement.getBoundingClientRect()
  return [...doc.querySelectorAll('[data-o]')].filter(el => [...el.getClientRects()].some(r => {
    const x = frame.left + (r.left + r.right) / 2, y = frame.top + (r.top + r.bottom) / 2
    return x > 0 && x < innerWidth && y > 0 && y < innerHeight
  }))
}
$('page-known').onclick = () => {
  const lemmas = [...new Set(onPage().map(lemmaOf))].filter(l => statusOf(l) === 'unknown')
  bars.forEach(b => { b.hidden = true })
  if (!lemmas.length) return toast('No unknown words on this page.')
  change(lemmas, 'known')
  toast(`${lemmas.length} words marked as known.`, () => change(lemmas, 'unknown'))
}

// --- words read without a tap ---

const FASTEST = 1200 // characters per minute. A page turned faster than this was not read.
let tapped = new Set(), readTimer

const watchPage = () => {
  clearTimeout(readTimer)
  if (document.hidden) return
  const words = onPage(), length = words.reduce((n, el) => n + lexicon.words[el.dataset.w].s.length, 0)
  readTimer = setTimeout(() => {
    const seen = {}
    for (const el of words) {
      const lemma = lemmaOf(el)
      // Furigana helps only with kanji, so only words written with kanji count.
      if (/\p{Script=Han}/u.test(lexicon.words[el.dataset.w].s) && statusOf(lemma) === 'unknown' && !tapped.has(lemma)) seen[lemma] ??= +el.dataset.o
    }
    if (Object.keys(seen).length) readPage(id, lexicon.parts[view.renderer.getContents()[0].index][0], seen)
  }, Math.max(3000, length / FASTEST * 60000))
}
document.addEventListener('visibilitychange', async () => {
  if (!view || !place) return
  watchPage()
  if (document.hidden) return
  await load() // the book can stay open for days
  paint(view.renderer.getContents()[0].doc)
})

// --- position ---

const partOf = ({ section, offset }) => lexicon.parts.findLastIndex(([s, start]) => s === section && start <= offset)

const target = position => {
  const index = partOf(position)
  if (index < 0) return null
  return { index, anchor: doc => [...doc.querySelectorAll('[data-o]')].findLast(e => +e.dataset.o <= position.offset) ?? 0 }
}

// The first word that starts on the page. A word that began on the page before would make the
// book open one page earlier each time.
const firstWord = range => {
  const { startContainer: node, startOffset } = range, doc = node.ownerDocument
  const at = node.nodeType === 1 ? node.childNodes[startOffset] ?? node : node
  const around = (at.nodeType === 1 ? at : at.parentElement).closest('[data-o]')
  if (around) {
    const before = doc.createRange()
    before.setStart(around, 0)
    before.setEnd(node, startOffset)
    if (!before.toString()) return around
  }
  return [...doc.querySelectorAll('[data-o]')].find(e => at.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING && !e.contains(at) && e.dataset.o !== around?.dataset.o)
}

let automatic = false // the app goes to a place, not the reader
let moved = false // whether the reader left the place where the book opened
let still // where the page is, as long as the reader has not moved it

const onRelocate = ({ detail: { reason } }) => {
  const detail = view.lastLocation, layout = reason === 'anchor' // the same place after a new layout
  if (!Number.isFinite(detail.fraction)) return // the page has no layout yet, so its place is wrong
  if (automatic || layout) still = view.renderer.start
  const index = view.renderer.getContents()[0]?.index
  const now = `${index}:${detail.location?.current}:${detail.fraction}`
  if (now === place) return // foliate-js also sends this after a tap that does not move the page
  place = now
  if (!layout) {
    closeSheet()
    tapped = new Set()
  }
  watchPage()
  const chapter = [...$('chapter').options].findLast(o => +o.dataset.index <= index)
  if (chapter) chapter.selected = true
  // Opening a book does not move it, so it must not replace a newer position from another device.
  if (automatic || layout) return
  moved = true
  const [section, start] = lexicon.parts[index] ?? [index, 0]
  const word = detail.range && firstWord(detail.range)
  setPosition(id, { section, offset: word ? +word.dataset.o : start, fraction: detail.fraction })
}

const open = async position => {
  const to = position && target(position)
  automatic = true
  try {
    await (to ? view.renderer.goTo(to) : view.renderer.next())
  } finally {
    automatic = false
  }
}

// The server answered after the book opened: show its words, and go to a newer position from another
// device, unless the reader has moved, or is moving the page now.
const follow = async opened => {
  const stays = moved || view.renderer.start !== still
  paint(view.renderer.getContents()[0].doc)
  const newer = getPosition(id)
  if (stays || !newer || !target(newer) || newer.section === opened?.section && newer.offset === opened.offset) return
  await open(newer)
}

// --- settings ---

const apply = () => {
  closeSheet()
  applyTheme()
  saveSettings()
  view.renderer.setAttribute('flow', settings.flow)
  view.renderer.setAttribute('gap', `${settings.margin}%`)
  view.renderer.setStyles(styles())
}
for (const name of ['furigana', 'flow', 'theme', 'margin']) {
  $(name).value = settings[name]
  $(name).onchange = e => { settings[name] = e.target.value; apply() }
}
const resize = by => () => { settings.textSize = Math.min(40, Math.max(12, settings.textSize + by)); apply() }
$('smaller').onclick = resize(-2)
$('larger').onclick = resize(2)
$('chapter').onchange = e => view.goTo(e.target.value)
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => view?.renderer.setStyles(styles()))

const onKey = e => {
  if (e.key === 'ArrowRight' || e.key === 'PageDown') view.next()
  else if (e.key === 'ArrowLeft' || e.key === 'PageUp') view.prev()
  else if (e.key === 'Escape') { closeSheet(); bars.forEach(b => { b.hidden = true }) }
}

// --- start ---

const get = async path => {
  const r = await bookFile(id, path)
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `The server answered with error ${r.status}.`)
  return r
}

const chapters = async book => {
  const flat = (items, depth) => (items ?? []).flatMap(i => [{ ...i, depth }, ...flat(i.subitems, depth + 1)])
  const options = []
  for (const item of flat(book.toc, 0)) {
    const found = item.href && await book.resolveHref(item.href)
    if (!found) continue
    const o = new Option('　'.repeat(item.depth) + (item.label?.trim() || '…'), item.href)
    o.dataset.index = found.index
    options.push(o)
  }
  return options
}

const start = async () => {
  applyTheme()
  const synced = load()
  const [info, blob, words, sentences] = await Promise.all([get('').then(r => r.json()), get('/book.epub').then(r => r.blob()), get('/lexicon').then(r => r.json()),
    get('/translations').then(r => r.json()).catch(() => ({}))]) // a book downloaded by an older version has no such file
  lexicon = words
  translations = sentences
  german = lexicon.language === 'de'
  if (german) {
    for (const e of document.querySelectorAll('[lang=ja]')) e.lang = 'de'
    // German has no furigana, so a known word looks like an unknown one.
    $('furigana').parentElement.hidden = $('page-known').hidden = true
  }
  document.title = $('title').textContent = info.title
  const book = await makeBook(new File([blob], 'book.epub'))
  book.dir = 'ltr' // Vertical books say right to left, which does not fit horizontal text.
  view = document.createElement('foliate-view')
  $('page').append(view)
  await view.open(book)
  view.addEventListener('load', ({ detail: { doc } }) => {
    paint(doc)
    doc.addEventListener('click', e => onClick(doc, e))
    doc.addEventListener('keydown', onKey)
  })
  view.renderer.addEventListener('relocate', onRelocate) // the event of the view has no reason
  view.renderer.setAttribute('max-column-count', '1')
  $('chapter').replaceChildren(...await chapters(book))
  apply()
  const saved = getPosition(id)
  await open(saved)
  $('message').hidden = true
  synced.then(() => follow(saved)).catch(console.error)
}

addEventListener('keydown', onKey)
$('page').addEventListener('click', onEmptyClick) // the margins around the text
start().catch(e => { console.error(e); $('message').textContent = `The book did not open. ${e.message}` })
