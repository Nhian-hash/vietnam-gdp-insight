/* Lightweight navigation and motion helpers shared by dashboard sections. */
(() => {
  const nav = document.querySelector("nav.nav");
  if (!nav) return;

  // Keep the existing menu structure; this only groups the current route buttons.
  if (!nav.querySelector(".nav-group")) {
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
  }

  const easing = "cubic-bezier(0.22, 1, 0.36, 1)";
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  const supportsWAAPI = typeof Element !== "undefined"
    && typeof Element.prototype.animate === "function";
  const indicator = document.createElement("span");
  indicator.className = "nav-active-marker";
  indicator.setAttribute("aria-hidden", "true");
  nav.prepend(indicator);

  let transitionId = 0;
  let markerFrame = 0;
  const runningAnimations = new Set();
  let navigationChartRender = false;

  // Chart wrappers use this flag to animate only charts drawn during navigation.
  window.VmestChartMotion = {
    get navigationRender() { return navigationChartRender; },
    setNavigationRender(value) { navigationChartRender = Boolean(value); },
  };

  function cancelRunningAnimations() {
    for (const animation of runningAnimations) {
      try { animation.cancel(); } catch { /* A detached node may already be gone. */ }
    }
    runningAnimations.clear();
  }

  function clearTransitionState() {
    document.querySelectorAll(".page.is-exiting").forEach((page) => {
      page.classList.remove("is-exiting");
    });
    document.querySelector(".content")?.classList.remove("page-transitioning");
  }

  function animateNode(node, keyframes, { duration = 250, delay = 0 } = {}) {
    if (!node || reduceMotion.matches || !supportsWAAPI) return Promise.resolve();

    let animation;
    try {
      animation = node.animate(keyframes, {
        duration,
        delay,
        easing,
        fill: "both",
      });
    } catch {
      return Promise.resolve();
    }

    runningAnimations.add(animation);
    return animation.finished
      .catch(() => {})
      .then(() => {
        runningAnimations.delete(animation);
        try { animation.cancel(); } catch { /* Animation already settled. */ }
      });
  }

  function revealPageContents(page) {
    if (!page || reduceMotion.matches || !supportsWAAPI) return;

    const title = page.querySelector(".welcome h1, :scope > .section-head h2, .section-head h2");
    const summary = page.querySelector(":scope > .welcome .welcome-note, .arena-summary");
    const insight = page.querySelector(".vmest-insight-card");
    const kpis = [...page.querySelectorAll(".kpi")].slice(0, 4);
    const panels = [...page.querySelectorAll(".panel")]
      .filter((panel) => !panel.parentElement?.closest(".panel"))
      .slice(0, 5);
    const nodes = [...new Set([title, summary, insight, ...kpis, ...panels].filter(Boolean))];

    // Limit the whole reveal to six 30 ms offsets; table rows remain static.
    nodes.slice(0, 11).forEach((node, index) => {
      animateNode(node, [
        { opacity: 0, transform: "translateY(8px) scale(.99)" },
        { opacity: 1, transform: "translateY(0) scale(1)" },
      ], { duration: 250, delay: Math.min(index, 5) * 30 });
    });
  }

  function updateSidebar() {
    const activeLink = nav.querySelector(".nav-link.active");
    if (!activeLink) {
      indicator.style.opacity = "0";
      return;
    }

    const navRect = nav.getBoundingClientRect();
    const linkRect = activeLink.getBoundingClientRect();
    const y = nav.scrollTop + linkRect.top - navRect.top;
    const scaleY = Math.max(1, linkRect.height / 3);
    const accent = getComputedStyle(activeLink).getPropertyValue("--nav-accent").trim();
    indicator.style.setProperty("--vmest-active-marker-color", accent || "#9aa9b8");
    indicator.style.setProperty("--vmest-active-y", `${y}px`);
    indicator.style.setProperty("--vmest-active-scale", String(scaleY));
    indicator.style.opacity = "1";
  }

  function scheduleSidebarUpdate() {
    if (markerFrame) cancelAnimationFrame(markerFrame);
    markerFrame = requestAnimationFrame(() => {
      markerFrame = 0;
      updateSidebar();
    });
  }

  function navigate(pageId, activate) {
    const next = document.getElementById(pageId);
    if (!next) return;

    const current = document.querySelector(".page.active");
    if (current === next) return;

    // A new click supersedes any unfinished transition immediately; no stale queue.
    const token = ++transitionId;
    cancelRunningAnimations();
    clearTransitionState();

    const container = current?.parentElement || next.parentElement;
    if (current && !reduceMotion.matches && supportsWAAPI) {
      container?.classList.add("page-transitioning");
      current.classList.add("is-exiting");
    }

    window.VmestChartMotion?.setNavigationRender(true);
    try {
      activate();
    } catch (error) {
      console.error("Không thể hiển thị trang V-MEST:", error);
    } finally {
      window.VmestChartMotion?.setNavigationRender(false);
    }
    updateSidebar();

    if (!current || reduceMotion.matches || !supportsWAAPI) {
      current?.classList.remove("is-exiting");
      container?.classList.remove("page-transitioning");
      return;
    }

    const exit = animateNode(current, [
      { opacity: 1, transform: "translateY(0)" },
      { opacity: 0, transform: "translateY(-5px)" },
    ], { duration: 125 });
    const enter = animateNode(next, [
      { opacity: 0, transform: "translateY(8px)" },
      { opacity: 1, transform: "translateY(0)" },
    ], { duration: 270, delay: 25 });

    revealPageContents(next);
    Promise.allSettled([exit, enter]).then(() => {
      if (token !== transitionId) return;
      current.classList.remove("is-exiting");
      container?.classList.remove("page-transitioning");
    });
  }

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) return;
    ++transitionId;
    cancelRunningAnimations();
    clearTransitionState();
  });
  reduceMotion.addEventListener?.("change", (event) => {
    if (!event.matches) return;
    ++transitionId;
    cancelRunningAnimations();
    clearTransitionState();
  });

  window.VmestPageMotion = { navigate, updateSidebar, revealPageContents };
  nav.addEventListener("scroll", scheduleSidebarUpdate, { passive: true });
  window.addEventListener("resize", scheduleSidebarUpdate, { passive: true });
  window.addEventListener("pageshow", scheduleSidebarUpdate, { passive: true });
  requestAnimationFrame(scheduleSidebarUpdate);
})();
