// The /manage/ pages: the side panel, the search at the top, filters and ticked rows.
// Without this file every link opens a normal page and every form still works.
(() => {
  const load = (url, options = {}) =>
    fetch(url, { ...options, headers: { "X-Panel": "1", ...options.headers } });

  // --- <a data-panel> opens its page next to the list. data-panel="small" is a question ---
  const panel = document.getElementById("panel");

  function fill(html) {
    panel.innerHTML = html;
    LeakGuard.setup(panel);
    panel.dispatchEvent(new CustomEvent("panel:filled", { bubbles: true }));
    const wrong = panel.querySelector("[aria-invalid=true]");
    const first = panel.querySelector("form :is(input:not([type=hidden]), select, textarea)");
    (wrong || first)?.focus();
  }

  async function open(link) {
    link.closest("[popover]")?.hidePopover();
    link.setAttribute("aria-busy", "true");
    try {
      const response = await load(link.href);
      const html = await response.text();
      // Logged out, or anything else that is not a panel: go there the normal way.
      if (!response.ok || !html.includes("data-panel-body")) return (location.href = link.href);
      const small = link.dataset.panel === "small";
      if (panel.open) panel.close();
      panel.classList.toggle("lg-drawer", !small);
      fill(html);
      panel.showModal();
      if (!small) fill(html); // showModal() moves the focus, so put it on the first field again
    } catch {
      location.href = link.href;
    } finally {
      link.removeAttribute("aria-busy");
    }
  }

  async function send(form, button) {
    button?.setAttribute("aria-busy", "true");
    try {
      const response = await load(form.action, { method: "POST", body: new FormData(form) });
      if (response.redirected) return (location.href = response.url);
      if (response.headers.get("Content-Type").includes("json")) {
        const { go } = await response.json();
        // The same list again keeps its filters and page. The server adds the message.
        const here = new URL(go, location.href).pathname === location.pathname;
        return here ? location.reload() : (location.href = go);
      }
      if (!response.ok) throw new Error(response.status);
      fill(await response.text());
    } catch {
      LeakGuard.toast("That did not work. Check your connection and try again.", true);
      button?.removeAttribute("aria-busy");
    }
  }

  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-panel]");
    if (link && !event.ctrlKey && !event.metaKey && !event.shiftKey) {
      event.preventDefault();
      open(link);
    }
    // "Go back" is a link on a page, and closes the panel here.
    if (event.target.closest("a[data-close]") && panel.open) event.preventDefault();
  });
  panel.addEventListener("submit", (event) => {
    if (!event.target.matches("[data-panel-form]")) return;
    event.preventDefault();
    send(event.target, event.submitter);
  });

  // --- Search: results while you type, arrow keys to move, Enter opens the search page ---
  const form = document.querySelector(".lg-top-search");
  const field = form.elements.q;
  const found = document.getElementById("found");
  let timer, asked;
  field.addEventListener("input", () => {
    clearTimeout(timer);
    const text = (asked = field.value.trim());
    if (!text) return (found.hidden = true);
    timer = setTimeout(async () => {
      const response = await load(`${form.action}?${new URLSearchParams({ q: text })}`).catch(() => {});
      if (!response?.ok || asked !== text) return; // a newer search is on its way
      found.innerHTML = await response.text();
      found.hidden = false;
    }, 180);
  });
  form.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      found.hidden = true;
      field.focus();
    }
    if (found.hidden || !["ArrowDown", "ArrowUp"].includes(event.key)) return;
    event.preventDefault();
    const stops = [field, ...found.querySelectorAll("a")];
    const next = stops.indexOf(document.activeElement) + (event.key === "ArrowDown" ? 1 : -1);
    stops[(next + stops.length) % stops.length].focus();
  });
  form.addEventListener("focusout", (event) => {
    if (!form.contains(event.relatedTarget)) found.hidden = true;
  });
  field.addEventListener("focus", () => {
    if (field.value.trim() && found.childElementCount) found.hidden = false;
  });

  // --- Filters: a list is enough to apply them. Dates wait for the button ---
  document.querySelectorAll("form[data-auto]").forEach((filters) => {
    if (filters.querySelector("[type=date]")) return;
    filters.querySelector("button").hidden = true;
    filters.addEventListener("change", (event) => {
      if (event.target.matches("select")) filters.requestSubmit();
    });
  });

  // --- Ticked rows: the bar with the button is there as long as a row is ticked ---
  document.querySelectorAll("[data-bulk]").forEach((list) => {
    const all = list.querySelector("[data-all]");
    if (!all) return;
    const boxes = [...list.querySelectorAll("input[name=pk]")];
    const update = () => {
      const number = boxes.filter((box) => box.checked).length;
      all.checked = number === boxes.length;
      all.indeterminate = number > 0 && number < boxes.length;
      list.querySelector("[data-count]").textContent = `${number} selected`;
    };
    all.addEventListener("change", () => {
      boxes.forEach((box) => (box.checked = all.checked));
      update();
    });
    boxes.forEach((box) => box.addEventListener("change", update));
    update();
  });

  // --- The worker pill asks the server every 10 seconds while someone looks at it ---
  setInterval(async () => {
    const pill = document.querySelector("[data-worker]");
    if (!pill || document.hidden) return;
    const response = await fetch(pill.dataset.worker).catch(() => {});
    if (!response?.ok || response.redirected) return;
    const worker = await response.json();
    document.querySelectorAll("[data-worker]").forEach((item) => {
      item.textContent = worker.pill;
      item.classList.toggle("lg-is-safe", worker.running);
      item.classList.toggle("lg-pill-live", worker.running);
      item.classList.toggle("lg-is-due", !worker.running);
    });
  }, 10000);
})();
