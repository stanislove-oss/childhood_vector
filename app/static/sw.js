const CACHE = "vector-v8";
const SHELL = ["/app", "/static/family/style.css", "/static/family/app.js", "/static/family/ui.js", "/static/family/places.js",
  "/static/family/icons.svg", "/static/family/olive-sprig.svg", "/static/prototype/nunito.ttf", "/static/icon.svg"];
self.addEventListener("install", e => e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL))));
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(keys =>
  Promise.all(keys.filter(key => key.startsWith("vector-") && key !== CACHE).map(key => caches.delete(key))))));
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (url.origin !== self.location.origin || !SHELL.includes(url.pathname) || e.request.method !== "GET") return;
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
