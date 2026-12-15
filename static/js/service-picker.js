// Filters the service tiles on every key and by category. service-search.js has the rules.
// The page works without this file: every tile is a normal link.
(() => {
  const picker = document.getElementById("service-picker");
  const field = picker.querySelector("#service-search");
  const count = picker.querySelector("#service-count");
  const everywhere = picker.querySelector("[data-all-categories]");
  const buttons = picker.querySelectorAll("[data-category]");
  const list = picker.querySelector(".lg-tiles");
  const manual = picker.querySelector("[data-manual-tile]");
  const manualLabel = manual.querySelector("[data-manual-text]");
  const manualText = manualLabel.textContent;
  const rows = new Map([...list.querySelectorAll("[data-slug]")].map((row) => [row.dataset.slug, row]));
  let category = "";

  const services = (number) => `${number} ${number === 1 ? "service" : "services"}`;

  function update() {
    const typed = field.value.trim();
    const found = ServiceSearch.search(typed, category);
    rows.forEach((row) => (row.hidden = true));
    found.forEach((service, index) => {
      const row = rows.get(service.slug);
      row.hidden = false;
      ServiceSearch.showName(row.querySelector("[data-name]"), service, typed);
      row.firstElementChild.classList.toggle("lg-tile-first", typed !== "" && index === 0);
      manual.parentElement.before(row); // the best result first
    });

    // The last tile always offers manual entry and carries the typed name over.
    const nothing = !found.length && typed !== "";
    manualLabel.textContent = nothing ? `Add "${typed}" manually` : manualText;
    manual.href = "?custom=" + encodeURIComponent(typed);
    const elsewhere = nothing && category ? ServiceSearch.search(typed).length : 0;
    everywhere.hidden = !elsewhere;
    if (!nothing) count.textContent = services(found.length);
    else if (elsewhere) count.textContent = `No match in this category, ${services(elsewhere)} in all.`;
    else count.textContent = "No match. Check the spelling, or add it yourself.";
  }

  function choose(value) {
    category = value;
    buttons.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.category === value)));
    update();
  }

  // The links that are on the page now.
  const tiles = () => [...list.querySelectorAll("li:not([hidden]) > .lg-tile")];

  field.addEventListener("input", update);
  // Enter picks the first result after typing. The arrow keys walk through the tiles.
  field.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== "ArrowDown") return;
    event.preventDefault();
    if (event.key === "Enter" && field.value.trim() !== "") tiles()[0].click();
    else tiles()[0].focus();
  });
  list.addEventListener("keydown", (event) => {
    const all = tiles();
    const columns = all.filter((tile) => tile.offsetTop === all[0].offsetTop).length;
    const steps = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: columns, ArrowUp: -columns };
    if (!(event.key in steps)) return;
    event.preventDefault();
    const next = all.indexOf(document.activeElement) + steps[event.key];
    if (next < 0) field.focus();
    else all[Math.min(next, all.length - 1)].focus();
  });
  buttons.forEach((button) =>
    button.addEventListener("click", () => choose(button.dataset.category))
  );
  everywhere.addEventListener("click", () => {
    choose("");
    field.focus();
  });

  picker.querySelectorAll("[data-picker-controls]").forEach((part) => (part.hidden = false));
  update();
})();
