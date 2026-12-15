// "Phone alerts" in Settings. Needs pwa.js. The browser asks for permission only
// after a press on "Turn on phone alerts", never when the page loads.
(() => {
  const box = document.querySelector("[data-push]");
  if (!box) return;
  const { isInstalled, isApple, canAlert } = window.LeakGuardApp;
  const problem = box.querySelector("[data-push-problem]");
  const JUST_ON = "leakguard-alerts-on";

  function show(state) {
    box.querySelectorAll("[data-state]").forEach((part) => {
      part.hidden = part.dataset.state !== state;
    });
  }
  function explain(text) {
    problem.querySelector("span").textContent = text;
    problem.hidden = !text;
  }

  // Which steps help when notifications are blocked. Only the help text uses the browser's name.
  function pickHelp() {
    const agent = navigator.userAgent;
    let name = "menu";
    if (isApple) name = "apple";
    else if (agent.includes("Android")) name = "android";
    else if (agent.includes("Firefox/")) name = "firefox";
    else if (agent.includes("Safari/") && !agent.includes("Chrome/")) name = "safari";
    box.querySelectorAll("[data-help]").forEach((part) => {
      part.hidden = part.dataset.help !== name;
    });
  }

  const rowOf = (device) =>
    device &&
    [...box.querySelectorAll("[data-endpoint]")].find((row) => row.dataset.endpoint === device.endpoint);

  async function thisDevice() {
    const registration = await navigator.serviceWorker.getRegistration();
    return registration ? registration.pushManager.getSubscription() : null;
  }

  async function start() {
    pickHelp();
    if (!canAlert) return show(isApple && !isInstalled ? "install" : "unsupported");
    if (Notification.permission === "denied") return show("blocked");
    const row = rowOf(await thisDevice());
    if (!row || Notification.permission !== "granted") return show("off");
    row.querySelector("[data-this]").hidden = false;
    show("on");
  }

  const bytes = (text) =>
    Uint8Array.from(atob(text.replaceAll("-", "+").replaceAll("_", "/")), (letter) => letter.charCodeAt(0));

  async function turnOn() {
    const permission = await Notification.requestPermission();
    if (permission === "denied") return show("blocked");
    if (permission !== "granted") {
      return explain("Your browser asks if LeakGuard may show notifications. Press the button again and choose Allow.");
    }
    const registration = await navigator.serviceWorker.ready;
    // An old one may belong to another account or to other keys.
    await (await registration.pushManager.getSubscription())?.unsubscribe();
    let device;
    try {
      device = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: bytes(box.dataset.push),
      });
    } catch {
      return explain(
        navigator.brave
          ? "In Brave, turn on \"Use Google services for push messaging\" in Settings, Privacy. Then try again."
          : "The browser could not reach its alert service. Check your internet connection, then try again."
      );
    }
    const { endpoint, keys } = device.toJSON();
    const hint = navigator.brave ? "brave" : navigator.maxTouchPoints > 1 ? "touch" : "";
    const response = await fetch(box.dataset.subscribe, {
      method: "POST",
      headers: { "X-CSRFToken": box.querySelector("[name=csrfmiddlewaretoken]").value },
      body: new URLSearchParams({ endpoint, ...keys, hint }),
    });
    if (!response.ok || response.redirected) throw new Error(response.status);
    sessionStorage.setItem(JUST_ON, "yes");
    location.reload(); // shows the new device in the list
  }

  box.querySelector("[data-push-on]").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    explain("");
    button.setAttribute("aria-busy", "true");
    try {
      await turnOn();
    } catch {
      explain("This did not work. Reload the page and try again.");
    }
    button.removeAttribute("aria-busy");
  });

  // Removing this device also stops it in the browser. The server removes it from the list.
  box.addEventListener("submit", async (event) => {
    const row = event.target.closest("[data-endpoint]");
    if (!row || !canAlert) return;
    event.preventDefault();
    try {
      const device = await thisDevice();
      if (rowOf(device) === row) await device.unsubscribe();
    } finally {
      event.target.submit();
    }
  });

  start().catch(() => show("off"));
  if (sessionStorage.getItem(JUST_ON)) {
    sessionStorage.removeItem(JUST_ON);
    LeakGuard.toast("Phone alerts are on for this device.");
  }
})();
