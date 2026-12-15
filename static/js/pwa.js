// Registers the service worker, and shows how to install LeakGuard on this device.
// What to show depends on what the browser can do. Its name only picks the help text.
(() => {
  const worker = "serviceWorker" in navigator;
  if (worker) navigator.serviceWorker.register("/sw.js").catch(() => {});

  const isInstalled =
    matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  // Only iPhones and iPads know "standalone" and have a touch screen. They install from the Share menu.
  const isApple = "standalone" in navigator && navigator.maxTouchPoints > 1;
  const canAlert = worker && "PushManager" in window && "Notification" in window;
  window.LeakGuardApp = { isInstalled, isApple, canAlert };

  const boxes = [...document.querySelectorAll("[data-install]")];
  if (!boxes.length || isInstalled) return;

  const DISMISSED = "leakguard-install-dismissed";
  const wasDismissed = () => {
    try {
      return localStorage.getItem(DISMISSED) === "yes";
    } catch {
      return false; // the browser blocks storage
    }
  };

  // Show one way to install: "button", "guide", "menu" or "none".
  function offer(way) {
    for (const box of boxes) {
      const canClose = box.querySelector("[data-install-close]");
      if (canClose && (way === "menu" || way === "none" || wasDismissed())) continue; // the dashboard stays quiet
      box.hidden = false;
      box.querySelectorAll("[data-way]").forEach((part) => {
        part.hidden = part.dataset.way !== way;
      });
    }
  }
  const hide = () => boxes.forEach((box) => (box.hidden = true));

  // The browser's own question, kept until someone presses our button.
  let question;
  addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    question = event;
    offer("button");
  });
  addEventListener("appinstalled", hide);
  if (isApple) offer("guide");
  else if (!("onbeforeinstallprompt" in window) && canAlert) {
    // Safari on a Mac and Firefox on Android install from their own menu. Firefox on a computer cannot.
    const agent = navigator.userAgent;
    const hasMenu = agent.includes("Android") || !agent.includes("Firefox/");
    offer(hasMenu ? "menu" : "none");
  }

  document.addEventListener("click", async (event) => {
    if (event.target.closest("[data-install-button]") && question) {
      question.prompt();
      const { outcome } = await question.userChoice;
      question = null; // it can be used once; the browser sends a new one when it may ask again
      if (outcome === "accepted") hide();
    }
    const close = event.target.closest("[data-install-close]");
    if (close) {
      close.closest("[data-install]").hidden = true;
      try {
        localStorage.setItem(DISMISSED, "yes");
      } catch {
        // It comes back on the next page. Settings always has it.
      }
    }
  });
})();
