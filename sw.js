/* Service Worker — Institut de l'Excellence (PWA + Android TWA)
 * Stratégie :
 * - Shell léger pré-caché (pages d'accueil, CSS, JS, icônes, page hors-ligne)
 * - HTML (navigation) : Network-First (catalogue toujours à jour + fallback cache / offline.html)
 * - Assets UI locaux (CSS, JS, couvertures, icônes, polices) : Stale-While-Revalidate borné
 * - Gros médias (PDF, MP4, MP3, APK, requêtes Range) et origines tierces : bypass direct réseau
 */
const SHELL_CACHE = 'ie-shell-v1';
const ASSETS_CACHE = 'ie-assets-v1';
const MAX_ASSET_ENTRIES = 160;

const PRECACHE_URLS = [
  '/',
  '/en/',
  '/ar/',
  '/offline.html',
  '/manifest.webmanifest',
  '/assets/css/style.css',
  '/assets/js/main.js',
  '/assets/img/favicon.svg',
  '/assets/img/icons/icon-192.png'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  const allowed = new Set([SHELL_CACHE, ASSETS_CACHE]);
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => !allowed.has(k)).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

const shouldBypass = (request, url) => {
  if (request.method !== 'GET') return true;
  if (url.origin !== self.location.origin) return true;
  if (request.headers.has('range')) return true;
  const p = url.pathname.toLowerCase();
  if (
    p.startsWith('/.well-known/') ||
    p.startsWith('/pdfs/') ||
    p.startsWith('/assets/video/') ||
    p.endsWith('.pdf') ||
    p.endsWith('.mp4') ||
    p.endsWith('.webm') ||
    p.endsWith('.mp3') ||
    p.endsWith('.apk') ||
    p === '/sw.js'
  ) {
    return true;
  }
  return false;
};

const trimCache = async (cacheName, maxItems) => {
  const cache = await caches.open(cacheName);
  const keys = await cache.keys();
  if (keys.length <= maxItems) return;
  const excess = keys.length - maxItems;
  await Promise.all(keys.slice(0, excess).map((k) => cache.delete(k)));
};

self.addEventListener('fetch', (event) => {
  const { request } = event;
  let url;
  try {
    url = new URL(request.url);
  } catch {
    return;
  }

  if (shouldBypass(request, url)) return;

  // 1. Navigations HTML : Network-First avec fallback cache puis /offline.html
  if (request.mode === 'navigate' || (request.headers.get('accept') || '').includes('text/html')) {
    event.respondWith((async () => {
      try {
        const netResp = await fetch(request);
        if (netResp && netResp.ok && netResp.type === 'basic') {
          const cache = await caches.open(SHELL_CACHE);
          cache.put(request, netResp.clone()).catch(() => {});
        }
        return netResp;
      } catch {
        const cached = await caches.match(request, { ignoreSearch: true });
        if (cached) return cached;
        return (await caches.match('/offline.html')) || new Response('Offline', {
          status: 503,
          headers: { 'Content-Type': 'text/plain; charset=utf-8' }
        });
      }
    })());
    return;
  }

  // 2. Assets statiques du site (CSS, JS, couvertures, icônes, polices) : Stale-While-Revalidate
  const isUiAsset = /\.(?:css|js|svg|png|webp|jpe?g|woff2?|ttf|webmanifest)$/i.test(url.pathname);
  if (isUiAsset) {
    event.respondWith((async () => {
      const cache = await caches.open(ASSETS_CACHE);
      const cached = await cache.match(request);
      const netPromise = fetch(request)
        .then((resp) => {
          if (resp && resp.ok && resp.type === 'basic') {
            cache.put(request, resp.clone()).then(() => trimCache(ASSETS_CACHE, MAX_ASSET_ENTRIES)).catch(() => {});
          }
          return resp;
        })
        .catch(() => null);
      return cached || (await netPromise) || new Response('', { status: 504 });
    })());
  }
});
