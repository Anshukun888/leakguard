// Plays the parts of motion.css that need to know what is on the screen, and counts
// the analytics numbers up. Without this file, or with reduced motion, nothing is hidden.
(function () {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  const parts = document.querySelectorAll("[data-motion]");
  const watcher = new IntersectionObserver(
    function (entries) {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.dataset.motion = "play";
        watcher.unobserve(entry.target);
      }
    },
    { rootMargin: "0px 0px -20% 0px" }
  );
  for (const part of parts) {
    // A part that is already well on the screen must not disappear first.
    if (part.getBoundingClientRect().top < innerHeight * 0.8) continue;
    part.dataset.motion = "wait";
    watcher.observe(part);
  }

  // "1,234 (56%)" counts up as a whole. The last step writes the original text back.
  const DURATION = 700;
  const numbers = [...document.querySelectorAll("[data-count]")].map((element) => ({
    node: element.firstChild,
    text: element.firstChild.data,
  }));
  if (!numbers.length) return;
  const start = performance.now();
  function step(now) {
    const part = Math.min(1, Math.max(0, (now - start) / DURATION));
    const eased = 1 - (1 - part) ** 3;
    for (const { node, text } of numbers) {
      node.data =
        part === 1
          ? text
          : text.replace(/\d[\d,]*/g, (digits) =>
              Math.round(digits.replaceAll(",", "") * eased).toLocaleString("en-US")
            );
    }
    if (part < 1) requestAnimationFrame(step);
  }
  requestAnimationFrame(step);
})();
