// Suggests services in the Quick add field while the first words are typed (an ARIA combobox).
// Without this file the field is a normal one, and the server finds the service.
(() => {
  const MOST = 6;
  const field = document.getElementById("quick-add");
  const picked = document.getElementById("quick-add-service");
  const list = document.getElementById("quick-add-list");
  const status = document.getElementById("quick-add-status");
  const logos = document.getElementById("quick-add-logos").content;
  let found = [];
  let active = -1;
  let rest = ""; // what follows the name in the line

  field.setAttribute("role", "combobox");
  field.setAttribute("aria-autocomplete", "list");
  field.setAttribute("aria-controls", list.id);
  field.setAttribute("aria-expanded", "false");

  // What is typed up to the cursor, as long as that is still the name.
  function nameSoFar() {
    const before = field.value.slice(0, field.selectionStart);
    const after = field.value.slice(field.selectionStart);
    const isName = before.trim() && !before.includes(",") && /^([\s,]|$)/.test(after);
    return isName ? { typed: before, rest: after } : null;
  }

  function close() {
    found = [];
    list.hidden = true;
    field.setAttribute("aria-expanded", "false");
    field.removeAttribute("aria-activedescendant");
    status.textContent = "";
  }

  function activate(index) {
    active = index;
    [...list.children].forEach((option, i) => option.setAttribute("aria-selected", i === index));
    if (index < 0) return field.removeAttribute("aria-activedescendant");
    field.setAttribute("aria-activedescendant", list.children[index].id);
    list.children[index].scrollIntoView({ block: "nearest" });
  }

  function suggest() {
    const name = nameSoFar();
    const matches = name ? ServiceSearch.search(name.typed) : [];
    if (!matches.length || !ServiceSearch.fold(name.typed)) return close();
    found = matches.slice(0, MOST);
    rest = name.rest.replace(/^[\s,]+/, "");
    list.replaceChildren(
      ...found.map((service, index) => {
        const option = document.createElement("li");
        option.id = `quick-add-option-${index}`;
        option.className = "lg-suggest-option";
        option.setAttribute("role", "option");
        const logo = logos.querySelector(`[data-slug="${service.slug}"]`).cloneNode(true);
        logo.setAttribute("aria-hidden", "true");
        const text = document.createElement("span");
        ServiceSearch.showName(text, service, name.typed);
        option.append(logo, text);
        return option;
      })
    );
    list.hidden = false;
    field.setAttribute("aria-expanded", "true");
    // With the whole name typed there is nothing to pick, so Enter sends the line.
    const whole = ServiceSearch.fold(name.typed) === ServiceSearch.fold(found[0].name);
    activate(whole ? -1 : 0);
    const more = matches.length > MOST ? `, the first ${MOST} are shown` : "";
    status.textContent = `${matches.length} ${matches.length === 1 ? "service" : "services"}${more}`;
  }

  function pick(index) {
    const service = found[index];
    field.value = `${service.name}, ${rest}`;
    picked.value = service.slug;
    picked.disabled = false;
    close();
    field.focus();
    field.setSelectionRange(field.value.length, field.value.length);
    status.textContent = `${service.name} chosen. Type the end date and the price.`;
  }

  field.addEventListener("input", () => {
    const service = ServiceSearch.search(picked.value ? field.value.split(",")[0] : "")[0];
    if (service?.slug !== picked.value) picked.disabled = true; // the name was changed
    suggest();
  });
  field.addEventListener("keydown", (event) => {
    if (list.hidden) {
      if (event.key !== "ArrowDown") return;
      suggest();
      if (!list.hidden) event.preventDefault(); // else the cursor leaves the name
      return;
    }
    const last = found.length - 1;
    if (event.key === "ArrowDown") activate(active < last ? active + 1 : 0);
    else if (event.key === "ArrowUp") activate(active > 0 ? active - 1 : last);
    else if (event.key === "Escape") close();
    else if ((event.key === "Enter" || event.key === "Tab") && active >= 0 && !event.shiftKey) pick(active);
    else return;
    event.preventDefault();
  });
  field.addEventListener("blur", close);
  // Keeps the focus in the field, so "blur" does not close the list before the click.
  list.addEventListener("pointerdown", (event) => event.preventDefault());
  list.addEventListener("mousedown", (event) => event.preventDefault());
  list.addEventListener("click", (event) => {
    const option = event.target.closest("[role=option]");
    if (option) pick([...list.children].indexOf(option));
  });
})();
