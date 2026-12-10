// Woordvondst service worker. Versie {{ version }} (verandert mee met de statische bestanden).
// - Statische bestanden (css/js/fonts/iconen): uit de cache, dus de app opent snel.
// - Pagina's en API: altijd van de server (je gegevens staan daar); zonder internet een nette offline-pagina.
const VERSION = {{ version | tojson }};
const CACHE = `woordvondst-${VERSION}`;
const PRECACHE = {{ precache | tojson }};
const OFFLINE = {{ offline | tojson }};

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE);
    // cache: "reload" = niet uit de HTTP-cache van de browser, maar vers van de server
    await cache.addAll([...PRECACHE, OFFLINE].map((u) => new Request(u, { cache: "reload" })));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) if (key !== CACHE) await caches.delete(key);
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;

  if (url.pathname.startsWith("/static/")) {
    event.respondWith((async () => {
      const cache = await caches.open(CACHE);
      const hit = await cache.match(req);
      if (hit) return hit;
      const res = await fetch(req);
      if (res.ok) cache.put(req, res.clone());
      return res;
    })());
    return;
  }

  if (req.mode === "navigate") {
    event.respondWith(fetch(req).catch(async () => (await caches.match(OFFLINE)) || Response.error()));
  }
});
