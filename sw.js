const CACHE = 'pachi-tracker-v1';
const PRECACHE_URLS = [
  './',
  './index.html',
  './manifest.webmanifest',
  './data/new-machines.json'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) =>
      Promise.allSettled(
        PRECACHE_URLS.map((url) =>
          fetch(url, { cache: 'no-store' })
            .then((res) => {
              if (res && res.ok) return cache.put(url, res);
            })
            .catch(() => {})
        )
      )
    ).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key.startsWith('pachi-tracker-') && key !== CACHE)
          .map((key) => caches.delete(key))
      )
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  const isSameOrigin = url.origin === self.location.origin;

  // 画面遷移（HTML）はネットワーク優先・最新取得時にキャッシュ更新、オフライン/5xx時はフォールバック
  if (request.mode === 'navigate') {
    event.respondWith(
      (async () => {
        const cache = await caches.open(CACHE);
        try {
          const fresh = await fetch(request);
          if (fresh && fresh.ok) {
            cache.put(request, fresh.clone());
          }
          if (fresh && fresh.status >= 500) {
            const cached = await cache.match(request) || await cache.match('./index.html') || await cache.match('./');
            if (cached) return cached;
          }
          return fresh;
        } catch (_err) {
          const cached = await cache.match(request) || await cache.match('./index.html') || await cache.match('./');
          if (cached) return cached;
          throw _err;
        }
      })()
    );
    return;
  }

  // 同一オリジンの静的ファイル（manifest / 新台JSON など）もオフライン時に使えるようキャッシュ対応
  if (isSameOrigin && (url.pathname.endsWith('/manifest.webmanifest') || url.pathname.endsWith('/data/new-machines.json'))) {
    event.respondWith(
      (async () => {
        const cache = await caches.open(CACHE);
        try {
          const fresh = await fetch(request);
          if (fresh && fresh.ok) {
            cache.put(request, fresh.clone());
          }
          return fresh;
        } catch (_err) {
          const cached = await cache.match(request);
          if (cached) return cached;
          throw _err;
        }
      })()
    );
  }
});
