// The landing page: says when things play. What they do is in landing.css.
(() => {
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const watch = (items, action, options) => {
    const watcher = new IntersectionObserver((entries) => entries.forEach(action), options);
    items.forEach((item) => watcher.observe(item));
    return watcher;
  };

  // --- The top bar is see-through on the first screen, then white ---
  const nav = document.querySelector("[data-nav]");
  const colour = () => nav.classList.toggle("is-solid", scrollY > 16);
  addEventListener("scroll", colour, { passive: true });
  colour();
  const menu = document.getElementById("page-menu");
  menu.addEventListener("click", (event) => event.target.closest("a") && menu.hidePopover());

  // --- The scene: rests when it is off screen, in a hidden tab, or when asked ---
  const scene = document.querySelector("[data-scene]");
  if (scene && !still) {
    const button = scene.querySelector("[data-pause]");
    let onScreen = false;
    let stopped = false;
    const update = () => {
      scene.classList.toggle("is-paused", stopped || !onScreen || document.hidden);
      button.querySelector("[data-when=playing]").hidden = stopped;
      button.querySelector("[data-when=paused]").hidden = !stopped;
    };
    button.hidden = false;
    button.addEventListener("click", () => {
      stopped = !stopped;
      update();
    });
    document.addEventListener("visibilitychange", update);
    watch([scene], (entry) => {
      onScreen = entry.isIntersecting;
      update();
    });
    scene.classList.add("is-playing");
  }

  // --- The numbers count up once. The box keeps the width of the last number. ---
  function count(entry) {
    if (!entry.isIntersecting) return;
    counted.unobserve(entry.target);
    const box = entry.target;
    const end = Number(box.dataset.count);
    const start = performance.now();
    const step = (now) => {
      const part = Math.min(1, (now - start) / 1200);
      box.textContent = Math.round(end * (1 - (1 - part) ** 3));
      if (part < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }
  const numbers = document.querySelectorAll("[data-count]");
  numbers.forEach((box) => {
    box.style.minWidth = `${box.offsetWidth}px`;
    box.style.textAlign = "right";
  });
  const counted = watch(still ? [] : numbers, count, { threshold: 0.6 });

  // --- The step in the middle of the screen shows its picture ---
  const list = document.querySelector("[data-steps]");
  if (list) {
    const steps = [...list.querySelectorAll("[data-step]")];
    const texts = steps.map((step) => step.querySelector(".lp-step-text"));
    list.classList.add("is-live");
    steps[0].classList.add("is-on");
    watch(
      texts,
      (entry) => {
        if (!entry.isIntersecting) return;
        const now = texts.indexOf(entry.target);
        steps.forEach((step, index) => step.classList.toggle("is-on", index === now));
      },
      { rootMargin: "-50% 0px -49% 0px" },
    );
  }

  // --- A feature tile plays its picture once, when it comes on screen ---
  const tiles = still ? [] : document.querySelectorAll("[data-seen]");
  tiles.forEach((tile) => tile.classList.add("is-waiting"));
  const seen = watch(
    tiles,
    (entry) => {
      if (!entry.isIntersecting) return;
      entry.target.classList.replace("is-waiting", "is-seen");
      seen.unobserve(entry.target);
    },
    { threshold: 0.35 },
  );
})();
