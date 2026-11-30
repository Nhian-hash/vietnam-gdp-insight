/* Organize the existing page links on older generated HTML. No routes or data change. */
(() => {
  const nav = document.querySelector("nav.nav");
  if (!nav || nav.querySelector(".nav-group")) return;

  const groups = [
    { label: "Tổng quan", aria: "Tổng quan", pages: ["overview"] },
    {
      label: "Phân tích kinh tế",
      aria: "Phân tích kinh tế",
      pages: ["macro", "macro-compare", "growth-drivers"],
    },
    {
      label: "Ngành & khu vực",
      aria: "Ngành và khu vực",
      pages: [
        "sector-agriculture",
        "sector-industry",
        "sector-services",
        "trade",
        "retail-fdi",
        "regional",
      ],
    },
    {
      label: "Mô hình & hệ thống",
      aria: "Mô hình và hệ thống",
      pages: ["models", "data-status", "project-info"],
    },
  ];

  const links = [...nav.querySelectorAll(":scope > .nav-link")];
  for (const group of groups) {
    const members = links.filter((link) => group.pages.includes(link.dataset.page));
    if (!members.length) continue;

    const wrapper = document.createElement("div");
    wrapper.className = "nav-group";
    wrapper.setAttribute("role", "group");
    wrapper.setAttribute("aria-label", group.aria);

    const label = document.createElement("span");
    label.className = "nav-group-label";
    label.textContent = group.label;
    wrapper.append(label, ...members);
    nav.append(wrapper);
  }

  const remaining = links.filter((link) => link.parentElement === nav);
  if (remaining.length) {
    const wrapper = document.createElement("div");
    wrapper.className = "nav-group";
    wrapper.setAttribute("role", "group");
    wrapper.setAttribute("aria-label", "Mục khác");
    const label = document.createElement("span");
    label.className = "nav-group-label";
    label.textContent = "Mục khác";
    wrapper.append(label, ...remaining);
    nav.append(wrapper);
  }
})();


/* Smooth, reduced-motion-aware transitions shared by every dashboard section. */
(() => {
  const nav = document.querySelector("nav.nav");
  if (!nav) return;

  const easing = "cubic-bezier(0.22, 1, 0.36, 1)";
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const supportsWAAPI = typeof Element !== "undefined" && typeof Element.prototype.animate === "function";
  const indicator = document.createElement("span");
  indicator.className = "nav-active-marker";
  indicator.setAttribute("aria-hidden", "true");
  nav.prepend(indicator);

  let transitioning = false;
  let queuedNavigation = null;
  let markerFrame = 0;

  function settleAnimation(animation) {
    return animation.finished.catch(() => {}).finally(() => animation.cancel());
  }

  function animateNodes(nodes, { duration = 380, delay = 0, stagger = 65, cap = 6 } = {}) {
    if (reduceMotion.matches || !supportsWAAPI || !nodes.length) return Promise.resolve();
    const promises = nodes.map((node, index) => {
      const animation = node.animate(
        [
          { opacity: 0, transform: "translateY(15px) scale(.97)", filter: "blur(6px)" },
          { opacity: 1, transform: "translateY(0) scale(1)", filter: "blur(0)" },
        ],
        {
          duration,
          delay: delay + Math.min(index, cap) * stagger,
          easing,
          fill: "both",
        },
      );
      return settleAnimation(animation);
    });
    return Promise.allSettled(promises);
  }

  function animateCountUp(node, page) {
    if (reduceMotion.matches || !supportsWAAPI) return;
    const original = node.textContent.trim();
    const match = original.match(/^([+-]?\d[\d.,]*)([\s\S]*)$/);
    if (!match) return;

    const numericText = match[1];
    const decimals = numericText.includes(",") ? numericText.split(",").at(-1).length : 0;
    if (decimals > 4) return;
    const value = Number(
      numericText.includes(",")
        ? numericText.replaceAll(".", "").replace(",", ".")
        : numericText.replaceAll(".", ""),
    );
    if (!Number.isFinite(value)) return;

    const formatter = new Intl.NumberFormat("vi-VN", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
    const started = performance.now();
    const duration = 620;
    const tick = (now) => {
      if (!node.isConnected || !page.classList.contains("active")) return;
      const progress = Math.min(1, (now - started) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      node.textContent = formatter.format(value * eased) + match[2];
      if (progress < 1) requestAnimationFrame(tick);
      else node.textContent = original;
    };
    requestAnimationFrame(tick);
  }

  function animateCharts(page) {
    if (reduceMotion.matches || !supportsWAAPI) return;
    page.querySelectorAll(".chart-wrap canvas, .arena-chart-wrap canvas").forEach((canvas, index) => {
      const kind = canvas.dataset.chartKind;
      const from = kind === "bar"
        ? { clipPath: "inset(100% 0 0 0)" }
        : kind === "line"
          ? { clipPath: "inset(0 100% 0 0)" }
          : { opacity: 0, transform: "scale(.985)" };
      const to = kind === "bar" || kind === "line"
        ? { clipPath: "inset(0 0 0 0)" }
        : { opacity: 1, transform: "scale(1)" };
      const animation = canvas.animate([from, to], {
        duration: kind === "scatter" ? 420 : 720,
        delay: 130 + Math.min(index, 4) * 55,
        easing,
        fill: "both",
      });
      settleAnimation(animation);
    });

    // The GDP structure pie is SVG; animate each slice without changing its values.
    const slices = [...page.querySelectorAll(".sector-pie-chart .sector-pie-slice")];
    animateNodes(slices, { duration: 520, delay: 170, stagger: 55, cap: 5 });
  }

  function animatePageContents(page) {
    if (!page || reduceMotion.matches || !supportsWAAPI) return Promise.resolve();

    const title = page.querySelector(".welcome h1")
      || page.querySelector(":scope > .section-head h2")
      || page.querySelector(".section-head h2");
    const frames = [...page.querySelectorAll(".welcome-note, .kpi, .panel, .arena-summary, .arena-note")];
    const charts = [...page.querySelectorAll(".chart-wrap, .arena-chart-wrap, .sector-pie-visual")];
    const tables = [...page.querySelectorAll(".table-wrap")];
    const firstRows = [...page.querySelectorAll("table tbody tr")].slice(0, 24);

    const work = [];
    if (title) work.push(animateNodes([title], { duration: 360, delay: 0, stagger: 0 }));
    work.push(animateNodes(frames, { duration: 360, delay: 70, stagger: 58, cap: 7 }));
    work.push(animateNodes(charts, { duration: 340, delay: 150, stagger: 62, cap: 5 }));
    work.push(animateNodes(tables, { duration: 330, delay: 205, stagger: 58, cap: 4 }));
    work.push(animateNodes(firstRows, { duration: 230, delay: 250, stagger: 20, cap: 23 }));
    page.querySelectorAll(".kpi-value").forEach((node) => animateCountUp(node, page));
    animateCharts(page);
    return Promise.allSettled(work);
  }

  function updateSidebar() {
    const activeLink = nav.querySelector(".nav-link.active");
    if (!activeLink) {
      indicator.style.opacity = "0";
      return;
    }
    const navRect = nav.getBoundingClientRect();
    const linkRect = activeLink.getBoundingClientRect();
    indicator.style.top = String(nav.scrollTop + linkRect.top - navRect.top) + "px";
    indicator.style.height = String(linkRect.height) + "px";
    indicator.style.opacity = "1";
  }

  function scheduleSidebarUpdate() {
    if (markerFrame) cancelAnimationFrame(markerFrame);
    markerFrame = requestAnimationFrame(() => {
      markerFrame = 0;
      updateSidebar();
    });
  }

  function drainQueue() {
    transitioning = false;
    const next = queuedNavigation;
    queuedNavigation = null;
    if (next && next.pageId !== document.querySelector(".page.active")?.id) {
      navigate(next.pageId, next.activate);
    }
  }

  function navigate(pageId, activate) {
    const request = { pageId, activate };
    if (transitioning) {
      queuedNavigation = request;
      return;
    }

    const current = document.querySelector(".page.active");
    const next = document.getElementById(pageId);
    if (!next) return;
    if (current === next) return;

    transitioning = true;
    const container = current?.parentElement || next.parentElement;
    if (current && !reduceMotion.matches) {
      container?.classList.add("page-transitioning");
      current.classList.add("is-exiting");
    }

    try {
      activate();
    } catch (error) {
      console.error("Không thể hiển thị trang V-MEST:", error);
    }
    updateSidebar();

    if (!current || reduceMotion.matches || !supportsWAAPI) {
      animatePageContents(next).finally(drainQueue);
      return;
    }

    const exit = current.animate(
      [
        { opacity: 1, filter: "blur(0)", transform: "scale(1)" },
        { opacity: 0, filter: "blur(8px)", transform: "scale(.98)" },
      ],
      { duration: 210, easing: "cubic-bezier(.4, 0, 1, 1)", fill: "both" },
    );
    const enter = next.animate(
      [
        { opacity: 0, filter: "blur(6px)", transform: "translateY(15px) scale(.97)" },
        { opacity: 1, filter: "blur(0)", transform: "translateY(0) scale(1)" },
      ],
      { duration: 370, delay: 95, easing, fill: "both" },
    );
    const contentReveal = new Promise((resolve) => {
      window.setTimeout(() => animatePageContents(next).then(resolve), 120);
    });

    Promise.allSettled([settleAnimation(exit), settleAnimation(enter), contentReveal]).then(() => {
      current.classList.remove("is-exiting");
      container?.classList.remove("page-transitioning");
      drainQueue();
    });
  }

  window.VmestPageMotion = { navigate, updateSidebar, animatePageContents };
  nav.addEventListener("scroll", scheduleSidebarUpdate, { passive: true });
  window.addEventListener("resize", scheduleSidebarUpdate, { passive: true });
  window.setTimeout(() => {
    updateSidebar();
    animatePageContents(document.querySelector(".page.active"));
  }, 120);
})();

