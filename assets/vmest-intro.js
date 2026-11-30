(() => {
  "use strict";

  const root = document.getElementById("vmest-intro");
  if (!root) return;

  const sourceBand = root.querySelector(".vmi-source-band");
  const sourcePause = root.querySelector(".vmi-source-pause");
  sourcePause?.addEventListener("click", () => {
    if (!sourceBand) return;
    const paused = sourceBand.classList.toggle("is-paused");
    sourcePause.setAttribute("aria-pressed", String(paused));
    sourcePause.setAttribute("aria-label", paused ? "Tiếp tục chuyển động nguồn dữ liệu" : "Tạm dừng chuyển động nguồn dữ liệu");
    const label = sourcePause.querySelector("span");
    if (label) label.textContent = paused ? "Tiếp tục" : "Tạm dừng";
    sourcePause.firstChild.textContent = paused ? "▶ " : "Ⅱ ";
  });

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const reveals = [...root.querySelectorAll(".vmi-reveal")];

  if (reduceMotion.matches || !("IntersectionObserver" in window)) {
    reveals.forEach((element) => element.classList.add("vmi-visible"));
  } else {
    let observer;
    try {
      observer = new IntersectionObserver((entries) => {
        for (const entry of entries) {
          if (!entry.isIntersecting) continue;
          entry.target.classList.add("vmi-visible");
          observer.unobserve(entry.target);
        }
      }, { threshold: 0.12, rootMargin: "0px 0px -30px 0px" });
      reveals.forEach((element) => observer.observe(element));
      // Hide unrevealed sections only after the observer is ready. If setup
      // fails, the default state keeps every section readable.
      document.body.classList.add("vmi-js");
    } catch (error) {
      observer?.disconnect();
      reveals.forEach((element) => element.classList.add("vmi-visible"));
    }
  }

  const counts = [...root.querySelectorAll("[data-vmi-count]")];
  const animateCount = (element) => {
    if (reduceMotion.matches) return;
    const target = Number(element.dataset.vmiCount);
    if (!Number.isFinite(target)) return;
    const start = performance.now();
    const duration = 850;
    const step = (now) => {
      const ratio = Math.min(1, (now - start) / duration);
      const eased = 1 - (1 - ratio) ** 3;
      element.textContent = String(Math.round(target * eased));
      if (ratio < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };

  if ("IntersectionObserver" in window && !reduceMotion.matches) {
    const countObserver = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        animateCount(entry.target);
        countObserver.unobserve(entry.target);
      }
    }, { threshold: 0.7 });
    counts.forEach((element) => countObserver.observe(element));
  }

  // The native same-origin View Transition API animates the page and shared logo
  // where supported; ordinary anchor navigation remains the fallback.
  root.querySelectorAll("a[data-vmi-enter]").forEach((link) => {
    link.addEventListener("click", () => link.classList.add("vmi-pressed"), { once: true });
  });
})();


