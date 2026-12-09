/* SlowBooks Pro service worker. Its one job is to let a phone or computer
   install SlowBooks Pro as an app, and to show a plain "can't be reached"
   page when the server is unreachable.

   It is network-only. It never stores a page, a report, an API answer or
   any of the books: the only things in its cache are the offline page and
   two public icons, all under /static/. A page load goes to the network as
   usual; only when the network itself fails does it answer with the offline
   page. An HTTP error (401, 500) is passed on unchanged. Everything else
   (/api, scripts, styles, PDFs, downloads) is not intercepted at all.

   Served from /sw.js (not /static/) with Service-Worker-Allowed: / so that
   its scope is the whole site. */
'use strict';
const CACHE = 'slowbooks-shell-v1';
const OFFLINE = '/static/offline.html';
const ICON = '/static/img/pwa-icon-192.png';
const SHELL = [OFFLINE, ICON];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.mode === 'navigate') {
    // A page load: the network, or the offline page when the network fails.
    event.respondWith(
      fetch(req).catch(() => caches.match(OFFLINE, { cacheName: CACHE }).then((r) => r || Response.error()))
    );
    return;
  }
  const url = new URL(req.url);
  if (req.method === 'GET' && url.origin === self.location.origin && url.pathname === ICON) {
    // The offline page's own icon: the network first, the stored copy only when offline.
    event.respondWith(
      fetch(req).catch(() => caches.match(req, { cacheName: CACHE }).then((r) => r || Response.error()))
    );
  }
  // Anything else is not intercepted: the browser fetches it as it would with no service worker.
});
