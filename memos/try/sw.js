'use strict';
// Bump this version when any of the static files changes.
const prefix = 'cjohnkim-memos-try-shell-';
const version = prefix + '3';
const scope = self.registration.scope;
const samples = new Set(['shopping','leaving','breakfast','home']
  .map(name=>new URL('samples/'+name+'.mp3',scope).href));
const assets = new Set([
  './', 'trial.js?v=5', 'trial.css?v=5', 'install.js', 'manifest.webmanifest', ...samples,
  'icon-192.png', 'icon-512.png', '/projects/reading.css'
].map(path => new URL(path, scope).href));
const asset = url => new Request(url, {
  credentials:'omit', referrerPolicy:'no-referrer', cache:'reload', redirect:'error'
});

self.addEventListener('install', event => {
  event.waitUntil(caches.open(version).then(cache => cache.addAll([...assets].map(asset)))
    .then(()=>self.skipWaiting()));
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const name of await caches.keys()) {
      if (name.startsWith(prefix) && name !== version) await caches.delete(name);
    }
    await self.clients.claim();
  })());
});
// Serve byte ranges from the four cached MP3s for native seeking offline.
async function excerpt(hit,range){
  const data=await hit.blob(), size=data.size;
  const start=range[1]?Number(range[1]):Math.max(0,size-Number(range[2]));
  const end=range[1]&&range[2]?Math.min(size-1,Number(range[2])):size-1;
  if(start>end)return new Response(null,{status:416,headers:{'Content-Range':'bytes */'+size}});
  return new Response(data.slice(start,end+1),{status:206,headers:{
    'Content-Type':'audio/mpeg','Accept-Ranges':'bytes','Content-Length':String(end-start+1),
    'Content-Range':'bytes '+start+'-'+end+'/'+size
  }});
}
self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET') return;
  let url = request.url;
  const range=/^bytes=(\d*)-(\d*)$/i.exec(request.headers.get('range')||'');
  if(request.headers.has('range')&&(!samples.has(url)||!range||!(range[1]||range[2])))return;
  if (request.mode === 'navigate') {
    const page = new URL(url);
    page.search = page.hash = '';
    if (page.href !== scope && page.href !== scope + 'index.html') return;
    url = scope;
  }
  // Never record runtime requests, query strings, recordings or notes.
  if (!assets.has(url)) return;
  event.respondWith(caches.open(version).then(cache => cache.match(url))
    .catch(() => undefined).then(hit => {
      if(!hit)return fetch(range?request:asset(url));
      return range?excerpt(hit,range):hit;
    }));
});
