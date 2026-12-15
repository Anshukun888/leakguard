// LeakGuard's service worker: the offline page and the phone alerts.
// Django fills in the two values below, see core/pwa.py.
const CACHE = "leakguard-{{ version }}";
const SHELL = {{ shell|safe }};
const OFFLINE = SHELL[0];

// --- Offline: only files that are the same for everyone. Pages with your data are never saved ---

self.addEventListener("install", (event) => {
  const fresh = SHELL.map((url) => new Request(url, { cache: "reload", credentials: "omit" }));
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(fresh)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  const removeOld = async () => {
    const names = await caches.keys();
    const old = names.filter((name) => name.startsWith("leakguard-") && name !== CACHE);
    await Promise.all(old.map((name) => caches.delete(name)));
    await self.clients.claim();
  };
  event.waitUntil(removeOld());
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== location.origin) return;
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => caches.match(OFFLINE)));
  } else if (SHELL.includes(url.pathname)) {
    event.respondWith(
      fetch(request).catch(async () => (await caches.match(url.pathname)) || Response.error())
    );
  }
});

// --- Phone alerts ---

self.addEventListener("push", (event) => {
  const message = event.data.json();
  event.waitUntil(
    self.registration.showNotification(message.title, {
      body: message.body,
      icon: message.icon,
      badge: message.badge,
      tag: message.tag, // the same reminder never shows twice
      data: message.data,
      actions: message.actions, // Safari and Firefox leave these out
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  const { action, notification } = event;
  notification.close();
  if (action === "snooze") event.waitUntil(remindLater(notification));
  else event.waitUntil(show(action === "guide" ? notification.data.guide : notification.data.url));
});

async function show(path) {
  const url = new URL(path, location.origin).href;
  const open = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  const here = open.find((page) => page.url === url);
  if (here) return here.focus();
  try {
    const page = await open[0].focus();
    if (await page.navigate(url)) return;
  } catch {
    // No page is open, or the browser does not let us change it.
  }
  return self.clients.openWindow(url);
}

// "Remind me later" without opening the app. It opens when the person has to log in first.
async function remindLater(notification) {
  const { data, tag, icon, badge } = notification;
  try {
    const { token } = await askFor("{% url 'reminders:push_token' %}");
    const answer = await askFor(data.snooze, {
      method: "POST",
      headers: { "X-CSRFToken": token, Accept: "application/json" },
    });
    const options = { body: answer.message, tag, icon, badge, data };
    await self.registration.showNotification("Remind me later", options);
  } catch {
    await show(data.url);
  }
}

async function askFor(url, options = {}) {
  const answer = await fetch(url, { redirect: "error", credentials: "same-origin", ...options });
  if (!answer.ok) throw new Error(answer.status);
  return answer.json();
}

// Sometimes the browser replaces its push address. Tell the server the new one.
self.addEventListener("pushsubscriptionchange", (event) => {
  const renew = async () => {
    const options = event.oldSubscription?.options;
    const device =
      event.newSubscription || (options && (await self.registration.pushManager.subscribe(options)));
    if (!device) return;
    const { token } = await askFor("{% url 'reminders:push_token' %}");
    const { endpoint, keys } = device.toJSON();
    await askFor("{% url 'reminders:push_subscribe' %}", {
      method: "POST",
      headers: { "X-CSRFToken": token },
      body: new URLSearchParams({ endpoint, ...keys }),
    });
  };
  event.waitUntil(renew().catch(() => {})); // logged out: the settings page offers it again
});
