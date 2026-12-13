// Kill switch.
//
// This build ships without a service worker, but an earlier one was installed
// on any client that opened the app before. Workbox marks hashed assets as
// immutable (`revision: null`), so such a client would keep serving the old
// entry chunk and ask for pages that no longer exist. On its next update check
// the browser installs this file instead, and it releases the client: caches
// are dropped, the registration is removed, and open tabs reload once.
//
// Safe to delete this file once no client can still be running the old worker.
self.addEventListener("install", () => self.skipWaiting());

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(keys.map((key) => caches.delete(key)));
      await self.registration.unregister();
      const clients = await self.clients.matchAll({ type: "window" });
      for (const client of clients) {
        client.navigate(client.url);
      }
    })(),
  );
});
