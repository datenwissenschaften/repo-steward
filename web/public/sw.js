// the console's service worker: it shows the steward's pushes and opens their thread on a tap
self.addEventListener("push", (event) => {
  const note = event.data.json();
  event.waitUntil(
    self.registration.showNotification(note.title, {
      body: note.body,
      tag: note.tag,
      icon: "/icons/icon-192.png",
      badge: "/icons/icon-192.png",
      data: { url: note.url },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = event.notification.data.url;
  event.waitUntil(
    self.clients.matchAll({ type: "window" }).then((windows) => {
      const open = windows.find((client) => "focus" in client);
      return open
        ? open.navigate(url).then((client) => client.focus())
        : self.clients.openWindow(url);
    }),
  );
});
