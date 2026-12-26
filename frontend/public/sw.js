/* InterAgent Protocol service worker: shows digest notifications and opens the linked page.
   It handles push events only; it does not cache pages or intercept requests. */
self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { body: event.data ? event.data.text() : "" };
  }
  const title = typeof data.title === "string" ? data.title.slice(0, 100) : "InterAgent Protocol";
  const body = typeof data.body === "string" ? data.body.slice(0, 300) : "There are updates in what you follow.";
  const url = typeof data.url === "string" && data.url.startsWith(self.location.origin) ? data.url : "/account";
  event.waitUntil(self.registration.showNotification(title, { body, data: { url }, tag: "iap-digest" }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = (event.notification.data && event.notification.data.url) || "/account";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((wins) => {
      for (const w of wins) if (w.url === url && "focus" in w) return w.focus();
      return self.clients.openWindow(url);
    }),
  );
});
