const CACHE_ESTATICO = 'cicloriesgo-static-v1';
const CACHE_DATOS = 'cicloriesgo-data-v1';

const RECURSOS_APP_SHELL = [
    '/',
    '/estadisticas',
    '/alertas',
    '/static/css/estilos.css',
    '/static/manifest.json',
    '/static/img/logo.png',
    '/static/img/favicon-32x32.png',
    '/static/img/apple-touch-icon.png'
];

self.addEventListener('install', event => {
    event.waitUntil(
        caches.open(CACHE_ESTATICO)
            .then(cache => cache.addAll(RECURSOS_APP_SHELL))
            .then(() => self.skipWaiting())
    );
});

self.addEventListener('activate', event => {
    event.waitUntil(
        caches.keys().then(keys =>
            Promise.all(
                keys
                    .filter(k => k !== CACHE_ESTATICO && k !== CACHE_DATOS)
                    .map(k => caches.delete(k))
            )
        ).then(() => self.clients.claim())
    );
});

self.addEventListener('fetch', event => {
    const req = event.request;
    if (req.method !== 'GET') return;

    const url = new URL(req.url);
    if (url.origin !== self.location.origin) return;

    if (url.pathname.startsWith('/api/') || req.headers.get('accept')?.includes('text/html')) {
        event.respondWith(
            fetch(req)
                .then(res => {
                    const copia = res.clone();
                    caches.open(CACHE_DATOS).then(cache => cache.put(req, copia));
                    return res;
                })
                .catch(() => caches.match(req))
        );
        return;
    }

    event.respondWith(
        caches.match(req).then(cached => {
            if (cached) return cached;
            return fetch(req).then(res => {
                const copia = res.clone();
                caches.open(CACHE_ESTATICO).then(cache => cache.put(req, copia));
                return res;
            });
        })
    );
});