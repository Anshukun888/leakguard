// Finds services while someone types. The same rules as guides/search.py, which explains how
// the two stay in sync. The numbers come from there, in "rules" next to the services.
window.ServiceSearch = (() => {
  const EXACT = 0, START = 1, WORD = 2, ALIAS = 3, INSIDE = 4, TYPO = 5;
  const data = JSON.parse(document.getElementById("service-data").textContent);
  const rules = data.rules;

  // Every letter that counts, with its place in the text, so the match can be marked later.
  // [[{letter, at}, ...], ...], one list per word.
  function words(text, plus = "") {
    const found = [[]];
    let at = 0;
    for (const sign of text || "") {
      const parts = sign === "+" ? ` ${plus} ` : sign.toLowerCase().normalize("NFKD");
      for (const letter of parts) {
        if (/[\p{L}\p{N}]/u.test(letter)) found.at(-1).push({ letter, at, end: at + sign.length });
        else if (!/\p{M}/u.test(letter)) found.push([]);
      }
      at += sign.length;
    }
    return found.filter((word) => word.length);
  }
  const join = (list) => list.flat().map((item) => item.letter).join("");
  const fold = (text) => join(words(text));
  const spellings = (text) =>
    text.includes("+") ? [words(text), words(text, "plus")] : [words(text)];

  function oneTypo(first, second) {
    if (first[0] !== second[0]) return false;
    let [a, b] = [[...first], [...second]];
    while (a.length && b.length && a[0] === b[0]) (a.shift(), b.shift());
    while (a.length && b.length && a.at(-1) === b.at(-1)) (a.pop(), b.pop());
    const swapped = a.length === 2 && b.length === 2 && a[0] === b[1] && a[1] === b[0];
    return swapped || Math.max(a.length, b.length) <= 1;
  }

  function hasTypo(typed, list) {
    const whole = join(list);
    const texts = [whole, ...list.map((word) => join([word]))];
    if (typed.length >= rules.typo_while_typing_from) {
      for (const extra of [-1, 0, 1]) texts.push(whole.slice(0, typed.length + extra));
    }
    return texts.some((text) => text.length >= rules.typo_from && oneTypo(typed, text));
  }

  const startsAtWord = (typed, list) =>
    list.findIndex((_, i) => join(list.slice(i)).startsWith(typed));

  function rank(typed, service) {
    const names = spellings(service.name);
    const others = service.aliases.flatMap(spellings);
    const all = [...names, ...others];
    if (names.some((list) => join(list) === typed)) return EXACT;
    if (names.some((list) => join(list).startsWith(typed))) return START;
    if (names.some((list) => startsAtWord(typed, list) >= 0)) return WORD;
    if (others.some((list) => join(list).startsWith(typed))) return ALIAS;
    if (typed.length >= rules.contains_from && all.some((list) => join(list).includes(typed)))
      return INSIDE;
    if (typed.length >= rules.typo_from && all.some((list) => hasTypo(typed, list))) return TYPO;
    return null;
  }

  // The best first. The services are already in the order of the admin, and sort() keeps it.
  function search(text, category = "") {
    const typed = fold(text);
    return data.services
      .filter((service) => !category || service.category === category)
      .map((service) => ({ service, rank: typed ? rank(typed, service) : EXACT }))
      .filter((row) => row.rank !== null)
      .sort((a, b) => a.rank - b.rank)
      .map((row) => row.service);
  }

  // Which part of a text was typed: [from, to], or null.
  function place(typed, text, typoToo) {
    for (const list of spellings(text)) {
      const letters = list.flat();
      let from = -1;
      const word = startsAtWord(typed, list);
      if (word >= 0) from = list.slice(0, word).flat().length;
      else if (typed.length >= rules.contains_from) from = join(list).indexOf(typed);
      if (from >= 0) return [letters[from].at, letters[from + typed.length - 1].end];
    }
    if (!typoToo) return null;
    for (const list of spellings(text)) {
      if (typed.length < rules.typo_from || !hasTypo(typed, list)) continue;
      const part = list.find((one) => oneTypo(typed, join([one]))) || list.flat();
      return [part[0].at, part.at(-1).end];
    }
    return null;
  }

  function marked(text, [from, to]) {
    const mark = document.createElement("mark");
    mark.className = "lg-mark";
    mark.textContent = text.slice(from, to);
    return [text.slice(0, from), mark, text.slice(to)];
  }

  // Writes the name into the element with the typed letters marked. If they are in another
  // name of the service, that name follows: "JioHotstar  jio cinema".
  function showName(element, service, text) {
    const typed = fold(text);
    element.replaceChildren(service.name);
    if (!typed) return;
    for (const typoToo of [false, true]) {
      const spot = place(typed, service.name, typoToo);
      if (spot) return element.replaceChildren(...marked(service.name, spot));
      for (const alias of service.aliases) {
        const found = place(typed, alias, typoToo);
        if (!found) continue;
        const also = document.createElement("small");
        also.append(...marked(alias, found));
        return element.replaceChildren(service.name, " ", also);
      }
    }
  }

  return { search, showName, fold };
})();
