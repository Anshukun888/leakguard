// The style guide's own buttons.
(() => {
  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-toast]");
    if (button) window.LeakGuard.toast(button.dataset.toast);
  });

  const motion = document.querySelector(".sg-motion");
  document.getElementById("play-motion").addEventListener("click", () => motion.classList.toggle("sg-play"));

  // On narrow screens the menu slides in.
  const menu = document.getElementById("guide-menu");
  const menuButton = document.querySelector(".sg-menu-button");
  const show = (open) => {
    menu.classList.toggle("sg-open", open);
    menuButton.setAttribute("aria-expanded", open);
  };
  menuButton.addEventListener("click", () => show(!menu.classList.contains("sg-open")));
  document.addEventListener("click", (event) => {
    if (!menuButton.contains(event.target) && !event.target.closest(".sg-side > :not(a)")) show(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !menu.classList.contains("sg-open")) return;
    show(false);
    menuButton.focus();
  });

  // Mark the section that is on screen in the menu.
  const links = new Map([...menu.querySelectorAll("a[href^='#']")].map((a) => [a.hash.slice(1), a]));
  const watcher = new IntersectionObserver(
    (entries) => entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      links.forEach((link) => link.removeAttribute("aria-current"));
      links.get(entry.target.id).setAttribute("aria-current", "true");
    }),
    { rootMargin: "-20% 0px -75%" },
  );
  document.querySelectorAll(".sg-section").forEach((section) => watcher.observe(section));
})();
