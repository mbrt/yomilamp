// Word statuses and positions. The server has the lasting copy. This browser keeps a second
// copy, and an outbox with the changes that the server has not confirmed yet.
import { read, write } from './settings.js'

const none = () => ({ words: {}, positions: {}, lookups: {}, pages: {} })
const outbox = () => ({ ...none(), ...read('outbox', {}) })
let state = { words: {}, positions: {}, ...read('state', {}) }
let recent = none() // the changes made since the last request for the server's copy, also those already sent
let sending, refreshing, timer

export const statusOf = lemma => state.words[lemma] ?? 'unknown'
export const getPosition = book => state.positions[book] ?? null // { section, offset, fraction, time }
export const wordsWith = status => Object.keys(state.words).filter(lemma => state.words[lemma] === status)

// How the server expects each kind of change in the outbox.
const KINDS = {
  words: (lemma, [status, time, context]) => ({ lemma, status, time, context }),
  positions: (book, place) => ({ book, ...place }),
  lookups: (lemma, time) => ({ lemma, time }),
  pages: (_, page) => page,
}
const changes = out => Object.keys(KINDS).flatMap(kind => Object.entries(out[kind]).map(([key, value]) => [kind, key, value]))

const post = async list => {
  const body = JSON.stringify(Object.fromEntries(Object.entries(KINDS).map(([kind, format]) =>
    [kind, list.filter(c => c[0] === kind).map(([, key, value]) => format(key, value))])))
  // keepalive lets the request finish when the page closes. Browsers allow it up to 64 KB.
  const r = await fetch('/api/sync', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, keepalive: body.length < 20000, signal: AbortSignal.timeout(20000) })
  if (r.ok) return
  if (r.status !== 422) throw new Error(`The server answered with error ${r.status}.`)
  // The server will never accept an invalid change. Find it and drop it, so that it does not block the others.
  if (list.length === 1) return console.error('The server refused a change.', list[0])
  const half = list.length >> 1
  await post(list.slice(0, half))
  await post(list.slice(half))
}

const send = async () => {
  const sent = changes(outbox())
  if (!sent.length) return
  await post(sent)
  const now = outbox() // a change made while sending stays in the outbox
  for (const [kind, key, value] of sent) if (JSON.stringify(now[kind][key]) === JSON.stringify(value)) delete now[kind][key]
  write('outbox', now)
  if (changes(now).length) sendSoon()
}
const flush = () => sending ??= send().finally(() => { sending = null })
const sendSoon = (delay = 500) => {
  clearTimeout(timer)
  timer = setTimeout(() => flush().catch(() => sendSoon(15000)), delay)
}

const change = edit => {
  const out = outbox()
  edit(recent)
  edit(out)
  write('outbox', out)
  write('state', state)
  sendSoon()
}
// context tells where the reader found the word: { book, section, begin, end, entries }.
export const setWords = (lemmas, status, context) => change(out => {
  const time = Date.now()
  for (const lemma of lemmas) {
    state.words[lemma] = status
    out.words[lemma] = [status, time, context]
  }
})
// The reader tapped a word. This is not a choice, so it changes only a guess.
export const lookUp = lemma => change(out => {
  if (state.words[lemma] === 'probable') delete state.words[lemma]
  out.lookups[lemma] = Date.now()
})
// The reader read a page. words maps each unknown word without a tap to its offset.
export const readPage = (book, section, words) => change(out => {
  const time = Date.now()
  out.pages[`${book}:${section}:${time}`] = { book, section, words, time }
})
export const setPosition = (book, place) => change(out => {
  state.positions[book] = out.positions[book] = { ...place, time: Date.now() }
})
export const forgetPosition = book => change(out => {
  delete state.positions[book]
  delete out.positions[book]
})

// Get the server's copy. Without a connection, keep the copy in this browser.
const refresh = async () => {
  try {
    await flush()
    recent = none()
    const r = await fetch('/api/sync', { signal: AbortSignal.timeout(20000) })
    if (!r.ok) return
    const fresh = await r.json()
    // The server's copy can be older than a change made or sent in the meantime.
    const out = outbox()
    for (const kind of ['words', 'positions', 'lookups']) Object.assign(out[kind], recent[kind])
    for (const [lemma, [status]] of Object.entries(out.words)) fresh.words[lemma] = status
    for (const lemma of Object.keys(out.lookups)) if (fresh.words[lemma] === 'probable') delete fresh.words[lemma]
    Object.assign(fresh.positions, out.positions)
    state = fresh
    write('state', state)
  } catch {
    sendSoon(15000)
  }
}

// Outside the tailnet, a request can hang instead of failing. Show the copy in this browser first,
// and do not make the reader wait for this.
export const load = () => refreshing ??= refresh().finally(() => { refreshing = null })

addEventListener('online', () => sendSoon(0))
addEventListener('pagehide', () => flush().catch(() => {}))
