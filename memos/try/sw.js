'use strict';
// Bump this version when any of the static files changes.
const prefix = 'cjohnkim-memos-try-shell-';
const version = prefix + '1';
const scope = self.registration.scope;
const assets = new Set([
  './', 'trial.js?v=3', 'trial.css?v=3', 'install.js', 'manifest.webmanifest',
  'icon-192.png', 'icon-512.png', '/projects/reading.css'
].map(path => new URL(path, scope).href));
const asset = url => new Request(url, {
  credentials:'omit', referrerPolicy:'no-referrer', cache:'reload', redirect:'error'
});

self.addEventListener('install', event => {
  event.waitUntil(caches.open(version).then(cache => cache.addAll([...assets].map(asset))));
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const name of await caches.keys()) {
      if (name.startsWith(prefix) && name !== version) await caches.delete(name);
    }
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET' || request.headers.has('range')) return;
  let url = request.url;
  if (request.mode === 'navigate') {
    const page = new URL(url);
    page.search = page.hash = '';
    if (page.href !== scope && page.href !== scope + 'index.html') return;
    url = scope;
  }
  // Never record runtime requests, query strings, recordings or notes.
  if (!assets.has(url)) return;
  event.respondWith(caches.open(version).then(cache => cache.match(url))
    .catch(() => undefined).then(hit => hit || fetch(asset(url))));
});
