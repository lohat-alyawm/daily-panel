const SHELL = 'dash-shell-v3';
const ASSETS = ['./', './index.html', './manifest.webmanifest', './icon-192.png', './icon-512.png'];
self.addEventListener('install', e => {
  e.waitUntil(caches.open(SHELL).then(c => c.addAll(ASSETS)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== SHELL).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  // data.json is generated data: never serve it from the cache, so a stale copy
  // can't be shown as current. The page handles its own loading and errors.
  if (url.pathname.endsWith('data.json')) return;
  // the page itself is network-first: a new deploy must reach the phone without
  // waiting for a cache name bump. Offline, the cached copy still answers.
  const isPage = req.mode === 'navigate' || url.pathname.endsWith('/') || url.pathname.endsWith('index.html');
  if (url.origin === location.origin && isPage) {
    e.respondWith(fetch(req).then(r => {
      if (r.ok) caches.open(SHELL).then(c => c.put(req, r.clone()));
      return r;
    }).catch(() => caches.match(req).then(hit => hit || caches.match('./index.html'))));
    return;
  }
  if (url.origin === location.origin) {
    e.respondWith(caches.match(req).then(hit => hit || fetch(req).then(r => {
      if (r.ok) caches.open(SHELL).then(c => c.put(req, r.clone()));
      return r;
    })));
  }
});
