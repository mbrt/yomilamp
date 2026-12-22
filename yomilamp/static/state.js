// Word statuses and positions. The server has the lasting copy. This browser keeps a second
// copy, and an outbox with the changes that the server has not confirmed yet.
import { read, write } from './settings.js'

const outbox = () => ({ words: {}, positions: {}, ...read('outbox', {}) })
let state = { words: {}, positions: {}, ...read('state', {}) }
let sending, timer

export const statusOf = lemma => state.words[lemma] ?? 'unknown'
export const getPosition = book => state.positions[book] ?? null // { section, offset, fraction, time }
export const countWords = () => {
  const all = Object.values(state.words)
  return { known: all.filter(s => s === 'known').length, learning: all.filter(s => s === 'learning').length }
}

// A change is ['words', lemma, [status, time]] or ['positions', book, place].
const changes = out => ['words', 'positions'].flatMap(kind => Object.entries(out[kind]).map(([key, value]) => [kind, key, value]))

const post = async list => {
  const body = JSON.stringify({
    words: list.filter(([kind]) => kind === 'words').map(([, lemma, [status, time]]) => ({ lemma, status, time })),
    positions: list.filter(([kind]) => kind === 'positions').map(([, book, place]) => ({ book, ...place })),
  })
  // keepalive lets the request finish when the page closes. Browsers allow it up to 64 KB.
  const r = await fetch('/api/sync', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body, keepalive: body.length < 20000 })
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
  edit(out)
  write('outbox', out)
  write('state', state)
  sendSoon()
}
export const setWords = (lemmas, status) => change(out => {
  const time = Date.now()
  for (const lemma of lemmas) {
    state.words[lemma] = status
    out.words[lemma] = [status, time]
  }
})
export const setPosition = (book, place) => change(out => {
  state.positions[book] = out.positions[book] = { ...place, time: Date.now() }
})
export const forgetPosition = book => change(out => {
  delete state.positions[book]
  delete out.positions[book]
})

// Get the server's copy. Without a connection, keep the copy in this browser.
export const load = async () => {
  try {
    await flush()
    const r = await fetch('/api/sync')
    if (!r.ok) return
    const fresh = await r.json(), out = outbox()
    for (const [lemma, [status]] of Object.entries(out.words)) fresh.words[lemma] = status
    Object.assign(fresh.positions, out.positions)
    state = fresh
    write('state', state)
  } catch {
    sendSoon(15000)
  }
}

addEventListener('online', () => sendSoon(0))
addEventListener('pagehide', () => flush().catch(() => {}))
