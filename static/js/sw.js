// Service worker: keeps pages a user has opened available offline (network first, cache as fallback).
const CACHE = 'school-v1';
const PRECACHE = ['/static/css/app.css', '/static/js/offline.js'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(PRECACHE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin) return;
  // Never cache the admin, API, M-Pesa or login pages.
  if (/^\/(admin|api|fees\/mpesa|accounts|transport\/api|hr\/api)/.test(url.pathname)) return;
  e.respondWith(
    fetch(req).then((resp) => {
      if (resp.ok && resp.type === 'basic') {
        const copy = resp.clone();
        caches.open(CACHE).then((c) => c.put(req, copy));
      }
      return resp;
    }).catch(() => caches.match(req).then((hit) => hit || new Response(
      '<h1>Offline</h1><p>This page has not been opened on this device before. Open it once while online to use it offline.</p>',
      { headers: { 'Content-Type': 'text/html' } })))
  );
});
