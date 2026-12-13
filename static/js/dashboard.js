// Buttons on the dashboard work without loading the page again. A form with data-quiet
// is sent in the background; the answer has new HTML for every [data-part].
(() => {
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const wait = (ms) => new Promise((done) => setTimeout(done, still.matches ? 0 : ms));
  const NUMBER = /[\d,]+(\.\d+)?/;
  const read = (text) => Number(text.match(NUMBER)[0].replaceAll(",", ""));
  const amounts = () => [...document.querySelectorAll("[data-count]")];

  // Counts from the old to the new amount in 400 ms. The text around the number stays.
  function count(item, before) {
    const text = item.textContent;
    const from = read(before);
    const to = read(text);
    if (from === to || still.matches) return;
    const decimals = text.includes(".") ? 2 : 0;
    const format = { minimumFractionDigits: decimals, maximumFractionDigits: decimals };
    const start = performance.now();
    requestAnimationFrame(function step(now) {
      const share = Math.min(1, (now - start) / 400);
      const value = from + (to - from) * (1 - (1 - share) ** 3);
      const shown = value.toLocaleString("en-US", format);
      item.textContent = share < 1 ? text.replace(NUMBER, shown) : text;
      if (share < 1) requestAnimationFrame(step);
    });
  }

  function show(parts) {
    const before = new Map(amounts().map((item) => [item.dataset.count, item.textContent]));
    for (const [name, html] of Object.entries(parts)) {
      const part = document.querySelector(`[data-part="${name}"]`);
      part.innerHTML = html;
      LeakGuard.setup(part);
    }
    for (const item of amounts()) {
      if (before.has(item.dataset.count)) count(item, before.get(item.dataset.count));
    }
  }

  document.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!form.matches("[data-quiet]")) return;
    event.preventDefault();
    const button = event.submitter;
    const body = new FormData(form, button);
    button.setAttribute("aria-busy", "true");
    try {
      const headers = { Accept: "application/json" };
      const response = await fetch(form.action, { method: "POST", body, headers });
      const answer = await response.json(); // fails on the log in page and on error pages
      const card = answer.success && form.closest("[data-card]");
      form.closest("dialog")?.close();
      if (card) {
        card.classList.add("lg-decision-out");
        await wait(250);
      }
      show(answer.parts);
      LeakGuard.toast(answer.message, !answer.success);
      // The pressed button is gone, so the keyboard goes on from the next card.
      const next = document.getElementById("decisions") || document.getElementById("content");
      next.focus({ preventScroll: true });
    } catch {
      location.reload(); // shows the log in page, or what is really saved
    }
  });
})();
