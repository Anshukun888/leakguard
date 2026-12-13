// The add and edit forms: length buttons that fill in the end date, and the reminder
// dates next to the form. The form works without this file.
(() => {
  const group = document.getElementById("trial-length");
  const preview = document.getElementById("preview");

  if (group) {
    const input = document.getElementById(group.dataset.input);
    const other = group.querySelector('[value=""]');
    // The server reads the date in this time zone, so write it in the same one.
    // The Swedish format is "2026-12-20 14:05", almost what the input needs.
    const inputText = (date) =>
      date
        .toLocaleString("sv-SE", {
          timeZone: group.dataset.timeZone,
          year: "numeric",
          month: "2-digit",
          day: "2-digit",
          hour: "2-digit",
          minute: "2-digit",
        })
        .replace(" ", "T");
    group.addEventListener("change", (event) => {
      const days = Number(event.target.value);
      if (!days) return;
      input.value = inputText(new Date(Date.now() + days * 24 * 60 * 60 * 1000));
      input.dispatchEvent(new Event("change"));
    });
    // The chosen length is wrong as soon as the user edits the date.
    input.addEventListener("input", () => (other.checked = true));
    group.hidden = false;
  }

  if (preview) {
    const input = document.getElementById(preview.dataset.input);
    const waiting = document.getElementById("preview-wait");
    let shown = input.value;
    let latest = 0;

    async function load() {
      if (input.value === shown) return;
      shown = input.value;
      const mine = ++latest;
      // A fast answer should not flash the grey bars first.
      const slow = setTimeout(() => preview.replaceChildren(waiting.content.cloneNode(true)), 150);
      const query = new URLSearchParams({ kind: preview.dataset.kind, date: input.value });
      let html = "";
      try {
        const response = await fetch(`${preview.dataset.url}?${query}`);
        if (response.ok && !response.redirected) html = await response.text();
      } catch {
        // Without a connection the panel stays empty. The form itself still works.
      }
      clearTimeout(slow);
      if (mine === latest) preview.innerHTML = html;
    }

    let timer;
    input.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(load, 250);
    });
    input.addEventListener("change", load);
  }
})();
