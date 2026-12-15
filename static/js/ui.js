// Behaviour for the parts in components.css. No libraries.
(() => {
  // --- Pop-ups: the browser opens and closes them, this puts them next to their button ---
  // The account menu has two buttons, one for phones, so take the one on screen.
  const buttonOf = (pop) => {
    const buttons = [...document.querySelectorAll(`[popovertarget="${pop.id}"]`)];
    return buttons.find((button) => button.getClientRects().length) || buttons[0];
  };

  function place(pop) {
    const button = buttonOf(pop).getBoundingClientRect();
    const edge = 8;
    const left = pop.classList.contains("lg-menu") ? button.right - pop.offsetWidth : button.left;
    const below = button.bottom + 6;
    const fits = below + pop.offsetHeight + edge < innerHeight;
    pop.style.left = `${Math.max(edge, Math.min(left, innerWidth - pop.offsetWidth - edge))}px`;
    pop.style.top = `${fits ? below : Math.max(edge, button.top - pop.offsetHeight - 6)}px`;
  }

  function setupPop(pop) {
    pop.addEventListener("toggle", (event) => event.newState === "open" && place(pop));
    if (!pop.hasAttribute("data-hover") || !matchMedia("(hover: hover)").matches) return;
    // With a mouse, the details open on hover and stay while the mouse is on them.
    const button = buttonOf(pop);
    let timer;
    const later = (action, wait) => () => {
      clearTimeout(timer);
      timer = setTimeout(action, wait);
    };
    const open = () => pop.matches(":popover-open") || pop.showPopover();
    const close = () => pop.contains(document.activeElement) || pop.hidePopover();
    button.addEventListener("mouseenter", later(open, 120));
    button.addEventListener("mouseleave", later(close, 200));
    pop.addEventListener("mouseenter", () => clearTimeout(timer));
    pop.addEventListener("mouseleave", later(close, 200));
    // A mouse click must not close what hover has just opened. (detail is 0 for a key press.)
    button.addEventListener("click", (event) => {
      if (event.detail && pop.matches(":popover-open")) event.preventDefault();
    });
  }

  // A pop-up would stay behind when the page moves, so it follows its button.
  const follow = () => document.querySelectorAll(".lg-pop:popover-open").forEach(place);
  addEventListener("scroll", follow, { capture: true, passive: true });
  addEventListener("resize", follow);

  // --- Dialogs: data-dialog="id" opens one. data-close or a click next to it closes it ---
  // data-confirm on a link asks first, in the dialog from components/confirm.html.
  function ask(link) {
    const dialog = document.getElementById("confirm");
    dialog.querySelector("form").action = link.href;
    dialog.querySelector("h2").textContent = link.dataset.confirm;
    dialog.querySelector("[data-text]").textContent = link.dataset.confirmText;
    dialog.querySelector("[data-yes]").textContent = link.dataset.confirmButton;
    link.closest("[popover]")?.hidePopover();
    dialog.showModal();
  }
  document.addEventListener("click", (event) => {
    const opener = event.target.closest("[data-dialog]");
    const question = event.target.closest("[data-confirm]");
    const newTab = event.ctrlKey || event.metaKey || event.shiftKey;
    if ((opener || question) && !newTab) {
      event.preventDefault();
      if (opener) document.getElementById(opener.dataset.dialog).showModal();
      else ask(question);
    }
    if (event.target.closest("[data-close]")) event.target.closest("dialog").close();
    if (!event.target.matches("dialog.lg-dialog")) return;
    const box = event.target.getBoundingClientRect();
    const inside =
      event.clientX >= box.left && event.clientX <= box.right &&
      event.clientY >= box.top && event.clientY <= box.bottom;
    if (!inside) event.target.close();
  });

  // --- Tabs: one Tab stop, then the arrow keys ---
  function setupTabs(list) {
    const tabs = [...list.querySelectorAll("[role=tab]")];
    const select = (tab) =>
      tabs.forEach((other) => {
        const on = other === tab;
        other.setAttribute("aria-selected", on);
        other.tabIndex = on ? 0 : -1;
        document.getElementById(other.getAttribute("aria-controls")).hidden = !on;
      });
    list.addEventListener("click", (event) => {
      const tab = event.target.closest("[role=tab]");
      if (tab) select(tab);
    });
    list.addEventListener("keydown", (event) => {
      const now = tabs.indexOf(document.activeElement);
      const keys = { ArrowRight: now + 1, ArrowLeft: now - 1, Home: 0, End: tabs.length - 1 };
      if (!(event.key in keys)) return;
      event.preventDefault();
      const tab = tabs[(keys[event.key] + tabs.length) % tabs.length];
      select(tab);
      tab.focus();
    });
  }

  // --- Countdowns: <time data-countdown datetime="..."> ---
  function timeLeft(end) {
    const minutes = Math.max(0, Math.ceil((end - Date.now()) / 60000));
    const days = Math.floor(minutes / 1440);
    const hours = Math.floor((minutes % 1440) / 60);
    if (!minutes) return "Ended";
    if (days) return `${days} ${days === 1 ? "day" : "days"}${hours ? ` ${hours} h` : ""} left`;
    return hours ? `${hours} h ${minutes % 60} min left` : `${minutes} min left`;
  }
  const tick = () =>
    document.querySelectorAll("[data-countdown]").forEach((item) => {
      item.textContent = timeLeft(new Date(item.dateTime));
    });
  setInterval(tick, 60000);

  // --- "/" goes to the field marked with data-slash ---
  document.addEventListener("keydown", (event) => {
    const field = document.querySelector("[data-slash]");
    const typing = event.target.closest("input, textarea, select, dialog");
    if (event.key !== "/" || event.ctrlKey || event.metaKey || typing || !field) return;
    event.preventDefault();
    field.focus();
  });

  // --- Toasts: cloned from <template id="toast">, or put on the page by the server ---
  function toast(text, isError = false) {
    const item = document.getElementById("toast").content.firstElementChild.cloneNode(true);
    item.querySelector(".lg-toast-text").textContent = text;
    if (isError) {
      item.classList.add("lg-toast-bad");
      const use = item.querySelector(".lg-icon use");
      use.setAttribute("href", use.getAttribute("href").replace(/#.*/, "#circle-alert"));
    }
    document.querySelector(".lg-toasts").append(item);
    setupToast(item);
  }
  function setupToast(item) {
    const close = () => {
      item.classList.add("lg-toast-out");
      setTimeout(() => item.remove(), 250);
    };
    item.querySelector("button").addEventListener("click", close);
    if (item.classList.contains("lg-toast-bad")) return; // a problem stays until it is read
    let timer = setTimeout(close, 6000);
    item.addEventListener("mouseenter", () => clearTimeout(timer));
    item.addEventListener("mouseleave", () => (timer = setTimeout(close, 2000)));
  }

  // --- Logos: if one cannot load, show the letter behind it ---
  function showLetter(image) {
    const letter = image.nextElementSibling;
    if (!image.closest(".lg-logo") || !letter) return;
    image.hidden = true;
    letter.hidden = false;
  }
  // "error" does not go up to the document, so listen on the way down.
  document.addEventListener("error", (event) => event.target.matches?.("img") && showLetter(event.target), true);
  // These failed before this script ran. Some browsers also say 0 for a good SVG, so decode() decides.
  document.querySelectorAll(".lg-logo img").forEach((image) => {
    if (image.complete && !image.naturalWidth) image.decode().catch(() => showLetter(image));
  });

  // --- Start: for the page, and again for HTML that arrives later ---
  function setup(root) {
    root.querySelectorAll(".lg-pop").forEach(setupPop);
    root.querySelectorAll("[role=tablist]").forEach(setupTabs);
    tick();
  }
  setup(document);
  document.querySelectorAll(".lg-toasts .lg-toast").forEach(setupToast);

  window.LeakGuard = { toast, setup };
})();
