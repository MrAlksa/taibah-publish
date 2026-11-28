/* Taibah Publish: presentation-only motion layer. No scroll listeners; IntersectionObserver only. */
(() => {
  const root = document.documentElement;
  const bar = document.querySelector(".topbar");
  const hero = document.querySelector(".hero");
  if (!("IntersectionObserver" in window)) return;

  // Solid top bar once most of the hero has scrolled away.
  if (bar && hero) {
    new IntersectionObserver(
      ([entry]) => bar.classList.toggle("is-solid", entry.intersectionRatio < 0.55),
      { threshold: [0, 0.55, 1] }
    ).observe(hero);
  }

  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  root.classList.add("js-motion");

  const io = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add("is-in");
        io.unobserve(entry.target);
      }
    },
    { rootMargin: "0px 0px -8% 0px", threshold: 0.06 }
  );

  document
    .querySelectorAll("#disclaimer, .col-form > .panel, #results-empty, .foot")
    .forEach((el, i) => {
      el.classList.add("reveal");
      el.style.setProperty("--reveal-delay", `${(i % 3) * 90}ms`);
      io.observe(el);
    });
})();
