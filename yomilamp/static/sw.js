// Keeps a copy of the app, so that it opens without a connection. The server puts VERSION and
// FILES above this line. When a file changes, both change, and the browser installs the new copy.
const CACHE = `app-${VERSION}`

addEventListener('install', e => e.waitUntil(
  caches.open(CACHE).then(cache => cache.addAll(FILES.map(path => new Request(path, { cache: 'reload' }))))))

addEventListener('activate', e => e.waitUntil(
  caches.keys().then(names => Promise.all(names.filter(n => n.startsWith('app-') && n !== CACHE).map(n => caches.delete(n))))))

// A page asks for the new copy after it has loaded, so it never mixes files of two versions.
addEventListener('message', e => { if (e.data === 'activate') skipWaiting() })

addEventListener('fetch', e => {
  const { origin, pathname } = new URL(e.request.url)
  if (e.request.method !== 'GET' || origin !== location.origin || pathname.startsWith('/api/') || pathname === '/login') return
  const path = pathname.startsWith('/read/') ? '/read.html' : pathname
  e.respondWith(caches.match(path, { cacheName: CACHE }).then(hit => hit ?? fetch(e.request)))
})
