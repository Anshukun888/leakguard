// Filters the service tiles as the user types or picks a category.
// The page works without this file: every tile is a normal link.
(function () {
  const picker = document.getElementById("service-picker");
  const services = JSON.parse(document.getElementById("service-data").textContent);
  const search = picker.querySelector("#service-search");
  const count = picker.querySelector("#service-count");
  const buttons = picker.querySelectorAll("[data-category]");
  const manualTile = picker.querySelector("[data-manual-tile]");
  const manualText = manualTile.textContent;
  let category = "";

  // Keep only letters and numbers, so "disney +" finds "Disney+".
  function simplify(text) {
    return text.toLowerCase().replace(/[^a-z0-9]/g, "");
  }

  function update() {
    const typed = search.value.trim();
    const wanted = simplify(typed);
    let shown = 0;

    services.forEach(function (service) {
      // Typing only symbols finds nothing; typing nothing finds everything.
      const textMatches =
        typed === "" ||
        (wanted !== "" && service.terms.some((term) => simplify(term).includes(wanted)));
      const visible = textMatches && (category === "" || service.category === category);
      picker.querySelector('[data-slug="' + service.slug + '"]').hidden = !visible;
      if (visible) shown += 1;
    });

    // The last tile always offers manual entry and carries the typed name over.
    manualTile.textContent =
      shown === 0 && typed !== "" ? 'Add "' + typed + '" manually' : manualText;
    manualTile.href = "?custom=" + encodeURIComponent(typed);
    count.textContent = describe(shown);
  }

  function describe(shown) {
    if (shown === 1) return "1 service";
    if (shown > 1) return shown + " services";
    if (category !== "") return "No match in this category. Choose All, or add it yourself.";
    return "No match. Check the spelling, or add it yourself.";
  }

  search.addEventListener("input", update);
  // Enter jumps past the category buttons to the first result. Enter again picks it.
  search.addEventListener("keydown", function (event) {
    if (event.key !== "Enter") return;
    event.preventDefault();
    picker.querySelector("li:not([hidden]) > .lg-tile").focus();
  });
  buttons.forEach(function (button) {
    button.addEventListener("click", function () {
      category = button.dataset.category;
      buttons.forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      update();
    });
  });

  picker.querySelector("[data-picker-controls]").hidden = false;
  update();
})();
