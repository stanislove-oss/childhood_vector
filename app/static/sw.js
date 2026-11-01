// Минимальный service worker: кэширует оболочку приложения, чтобы PWA открывалась быстро.
// API-запросы всегда идут в сеть (данные должны быть актуальными).
const CACHE = "vector-v2";
const SHELL = ["/app", "/static/style.css", "/static/app.js", "/static/icon.svg"];

self.addEventListener("install", (e) => e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL))));
self.addEventListener("activate", (e) =>
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))))
);
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (url.pathname.startsWith("/api/") || e.request.method !== "GET") return;
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
