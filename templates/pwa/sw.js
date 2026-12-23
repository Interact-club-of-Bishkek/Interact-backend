{% load static %}// Service worker приложения. Отдаётся с корня сайта (/sw.js), см. interact/pwa.py.
// Страницы и ответы API не сохраняются: в них личные данные волонтёров.
const CACHE = "interact-{{ PWA_VERSION }}";
const OFFLINE_URL = "{% url 'pwa-offline' %}";
const STATIC_PREFIX = "{% static '' %}";
const PRECACHE = [OFFLINE_URL, "{% static 'img/pwa/icon-192.png' %}"];
const STATIC_TYPES = ["image", "script", "style", "font"];

self.addEventListener("install", (event) => {
    event.waitUntil(
        caches.open(CACHE)
            .then((cache) => cache.addAll(PRECACHE.map((url) => new Request(url, { cache: "reload" }))))
            .then(() => self.skipWaiting())
    );
});

self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches.keys()
            .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
            .then(() => self.clients.claim())
    );
});

self.addEventListener("fetch", (event) => {
    const { request } = event;
    const url = new URL(request.url);
    if (request.method !== "GET" || url.origin !== self.location.origin) return;
    if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/admin/")) return;

    if (request.mode === "navigate") {
        event.respondWith(fetch(request).catch(() => caches.match(OFFLINE_URL)));
        return;
    }

    if (url.pathname.startsWith(STATIC_PREFIX) && STATIC_TYPES.includes(request.destination)) {
        event.respondWith(staleWhileRevalidate(event));
    }
});

// Сразу отдаём сохранённую копию, а свежую скачиваем в фоне к следующему разу.
async function staleWhileRevalidate(event) {
    const cache = await caches.open(CACHE);
    const cached = await cache.match(event.request);
    const fresh = fetch(event.request).then(async (response) => {
        if (response.status === 200) await cache.put(event.request, response.clone());
        return response;
    });
    if (!cached) return fresh;
    event.waitUntil(fresh.catch(() => {}));
    return cached;
}

self.addEventListener("push", (event) => {
    let data = {};
    try { data = event.data.json(); } catch (err) { /* пустое уведомление всё равно нужно показать */ }
    event.waitUntil(self.registration.showNotification(data.title || "Interact", {
        body: data.body || "",
        icon: "{% static 'img/pwa/icon-192.png' %}",
        badge: "{% static 'img/pwa/badge-96.png' %}",
        data: { url: data.url || "/login/" },
    }));
});

self.addEventListener("notificationclick", (event) => {
    event.notification.close();
    let url = new URL(event.notification.data.url, self.location.origin);
    if (url.origin !== self.location.origin) url = new URL("/login/", self.location.origin);
    event.waitUntil(openPage(url.href));
});

async function openPage(url) {
    const [client] = await self.clients.matchAll({ type: "window" });
    if (client) {
        try {
            await client.focus();
            return await client.navigate(url);
        } catch (err) { /* окно могло закрыться, откроем новое */ }
    }
    return self.clients.openWindow(url);
}
