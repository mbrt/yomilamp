// Books that this browser keeps for reading without a connection.
import { read, write } from './settings.js'

// Browsers allow this only over HTTPS and on localhost.
export const canDownload = 'caches' in globalThis && 'serviceWorker' in navigator
const store = () => caches.open('books')
const FILES = ['', '/book.epub', '/lexicon', '/translations']
const url = (id, path = '') => `/api/books/${id}${path}`

// The library entry of each downloaded book, by ID. The browser can clear the files on its own.
export const downloads = async () => {
  if (!canDownload) return {}
  const cache = await store(), kept = {}
  for (const [id, book] of Object.entries(read('downloads', {}))) if (await cache.match(url(id, '/book.epub'))) kept[id] = book
  return kept
}

export const download = async book => {
  // addAll keeps the old files if one request fails.
  await (await store()).addAll(FILES.map(path => url(book.id, path)))
  write('downloads', { ...read('downloads', {}), [book.id]: book })
  navigator.storage?.persist?.() // ask the browser not to clear the files
}

export const removeDownload = async id => {
  if (!canDownload) return
  const { [id]: _, ...rest } = read('downloads', {})
  write('downloads', rest)
  const cache = await store()
  await Promise.all(FILES.map(path => cache.delete(url(id, path))))
}

// A file of a book: from this device if it is here, or else from the server.
export const bookFile = async (id, path = '') =>
  (canDownload && await (await store()).match(url(id, path))) || fetch(url(id, path))

// The cover of a book, or null. This device keeps every cover, also of books that are not downloaded.
// A cover never changes, because the ID of a book is a hash of its file.
export const bookCover = async (id, online) => {
  const path = url(id, '/cover'), cache = canDownload && await store()
  const kept = cache && await cache.match(path)
  if (kept) return kept.blob()
  const r = online && await fetch(path)
  if (!r?.ok) return null
  if (cache) await cache.put(path, r.clone()).catch(console.error) // without free space, still show it
  return r.blob()
}

// Drop the covers of all books except these.
export const keepCovers = async ids => {
  if (!canDownload) return
  const cache = await store(), wanted = new Set(ids.map(id => url(id, '/cover')))
  for (const request of await cache.keys()) {
    const { pathname } = new URL(request.url)
    if (pathname.endsWith('/cover') && !wanted.has(pathname)) await cache.delete(request)
  }
}

if (canDownload) addEventListener('load', async () => {
  const registration = await navigator.serviceWorker.register('/sw.js')
  const activate = () => registration.waiting?.postMessage('activate')
  const watch = () => registration.installing?.addEventListener('statechange', activate)
  activate()
  watch() // the browser can find a new copy before this code runs
  registration.addEventListener('updatefound', watch)
  registration.update().catch(() => {}) // Chrome checks on its own only after a delay
})
