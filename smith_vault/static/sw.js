/* VERSION is added above this line by the server, so every release gets a fresh cache. */
const CACHE = 'sv-' + VERSION;
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(
  caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())));
/* The app shell is network first (so updates show up at once) with the cached copy as the offline fallback.
   Data, pictures and the update check always go to the server and are never stored here. */
self.addEventListener('fetch', e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== 'GET' || u.origin !== location.origin || u.pathname.startsWith('/api/') ||
      u.pathname.startsWith('/media/') || u.pathname === '/healthz') return;
  e.respondWith(fetch(r).then(res => {
    if (res.ok && !res.redirected) { const c = res.clone(); caches.open(CACHE).then(ca => ca.put(r, c)); }
    return res;
  }).catch(() => caches.match(r).then(m => m || (r.mode === 'navigate' ? caches.match('/') : Response.error()))));
});
