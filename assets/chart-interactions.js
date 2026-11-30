/* Accessible zoom, pan, and point inspection for V-MEST canvas and pie charts. */
(() => {
  const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const states = new WeakMap();
  const number = value => Number.isFinite(Number(value))
    ? Number(value).toLocaleString("vi-VN", { maximumFractionDigits: 2 })
    : "Chưa có dữ liệu";
  let announcer = document.getElementById("vmest-chart-announcer");
  if (!announcer) {
    announcer = document.createElement("div");
    announcer.id = "vmest-chart-announcer";
    announcer.className = "sr-only";
    announcer.setAttribute("aria-live", "polite");
    announcer.setAttribute("aria-atomic", "true");
    document.body.appendChild(announcer);
  }

  function rowsFor(kind, args) {
    if (kind === "lineChart") {
      const [, labels = [], series = []] = args;
      return labels.map((label, index) => [
        String(label),
        ...series.map(item => item.values?.[index] == null
          ? ""
          : `${item.name || "Giá trị"}: ${number(item.values[index])}`)
      ].filter(Boolean).join(" · "));
    }
    if (kind === "barChart") {
      const [, labels = [], values = [], options = {}] = args;
      return labels.map((label, index) =>
        `${label} · ${options.series || "Giá trị"}: ${number(values[index])}`);
    }
    if (kind === "scatterChart") {
      const points = args[1]?.points || [];
      return points.map(point =>
        `${point.year ?? ""} · X: ${number(point.x)} · Y: ${number(point.y)}`.trim());
    }
    return [];
  }

  function stateFor(target, label) {
    let state = states.get(target);
    if (state) {
      if (label) state.label = label;
      return state;
    }
    const container = target.closest(".chart-wrap,.arena-chart-wrap,.sector-pie-visual") || target.parentElement;
    if (!container) return null;
    state = { scale: 1, x: 0, y: 0, rows: [], index: 0, label: label || "Biểu đồ", container, pointer: null, pinch: null };
    states.set(target, state);
    container.classList.add("vmest-zoomable");
    const controls = document.createElement("div");
    controls.className = "vmest-chart-controls";
    controls.setAttribute("role", "group");
    controls.setAttribute("aria-label", `Điều khiển ${state.label}`);
    const zoomOut = document.createElement("button");
    zoomOut.type = "button";
    zoomOut.textContent = "−";
    zoomOut.setAttribute("aria-label", "Thu nhỏ biểu đồ");
    zoomOut.title = "Thu nhỏ";
    const percent = document.createElement("span");
    percent.className = "vmest-chart-zoom";
    percent.textContent = "100%";
    percent.setAttribute("aria-live", "off");
    const zoomIn = document.createElement("button");
    zoomIn.type = "button";
    zoomIn.textContent = "+";
    zoomIn.setAttribute("aria-label", "Phóng to biểu đồ");
    zoomIn.title = "Phóng to";
    const reset = document.createElement("button");
    reset.type = "button";
    reset.textContent = "↺";
    reset.setAttribute("aria-label", "Đặt lại kích thước biểu đồ");
    reset.title = "Đặt lại";
    controls.append(zoomOut, percent, zoomIn, reset);
    container.appendChild(controls);

    target.tabIndex = 0;
    target.setAttribute("aria-keyshortcuts", "ArrowLeft ArrowRight + - 0");
    const title = target.closest(".panel")?.querySelector(".panel-title")?.textContent?.trim();
    if (title && !target.getAttribute("aria-label")) target.setAttribute("aria-label", title);
    if (!target.hasAttribute("aria-describedby")) target.setAttribute("aria-describedby", announcer.id);
    target.addEventListener("keydown", event => {
      const current = states.get(target);
      if (!current) return;
      if (event.key === "+" || event.key === "=") {
        event.preventDefault(); zoomAt(target, current, current.scale + 0.25); return;
      }
      if (event.key === "-") {
        event.preventDefault(); zoomAt(target, current, current.scale - 0.25); return;
      }
      if (event.key === "0") {
        event.preventDefault(); resetZoom(target, current); return;
      }
      if ((event.key === "ArrowRight" || event.key === "ArrowLeft") && current.rows.length) {
        event.preventDefault();
        current.index = (current.index + (event.key === "ArrowRight" ? 1 : -1) + current.rows.length) % current.rows.length;
        announce(current, current.index);
      }
    });
    target.addEventListener("focus", () => {
      const current = states.get(target);
      if (current?.rows.length) announce(current, current.index);
    });
    target.addEventListener("pointerup", event => {
      if (event.pointerType === "touch") {
        const current = states.get(target);
        if (target.matches("svg.sector-pie-chart")) {
          const slice = event.target?.closest?.("path");
          const text = slice?.querySelector("title")?.textContent;
          if (text) announcer.textContent = text;
        } else if (typeof target.onmousemove === "function") {
          target.onmousemove(event);
          window.setTimeout(() => { const tip = document.getElementById("tooltip"); if (tip) tip.style.opacity = 0; }, 2600);
        }
        if (current?.rows.length) {
          const rect = target.getBoundingClientRect();
          current.index = Math.min(current.rows.length - 1, Math.max(0,
            Math.round(((event.clientX - rect.left) / Math.max(current.scale, 1)) / Math.max(rect.width / current.scale, 1) * (current.rows.length - 1))));
          announce(current, current.index);
        }
      }
    });
    if (target.matches("svg.sector-pie-chart")) {
      const slices = [...target.querySelectorAll("path")];
      state.rows = slices.map(slice => slice.querySelector("title")?.textContent || "").filter(Boolean);
      slices.forEach(slice => {
        slice.tabIndex = 0;
        slice.setAttribute("aria-label", slice.querySelector("title")?.textContent || "Phần biểu đồ");
        slice.addEventListener("focus", () => { announcer.textContent = slice.getAttribute("aria-label"); });
      });
    }
    target.addEventListener("pointerdown", event => {
      if (state.scale <= 1.001 || state.pinch) return;
      if (event.pointerType === "mouse" && event.button !== 0) return;
      if (event.pointerType === "touch" && !event.isPrimary) return;
      if (event.pointerType !== "mouse" && event.pointerType !== "touch") return;
      state.pointer = { id: event.pointerId, startX: event.clientX, startY: event.clientY, x: state.x, y: state.y };
      try { target.setPointerCapture(event.pointerId); } catch {}
      container.classList.add("vmest-chart-panning");
    });
    target.addEventListener("pointermove", event => {
      if (!state.pointer || state.pinch || state.pointer.id !== event.pointerId) return;
      state.x = state.pointer.x + event.clientX - state.pointer.startX;
      state.y = state.pointer.y + event.clientY - state.pointer.startY;
      clamp(state, target);
      paint(target, state);
    });
    const stopPan = event => {
      if (state.pointer && (event.pointerId === undefined || state.pointer.id === event.pointerId)) {
        state.pointer = null;
        container.classList.remove("vmest-chart-panning");
      }
    };
    target.addEventListener("pointerup", stopPan);
    target.addEventListener("pointercancel", stopPan);
    container.addEventListener("wheel", event => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      const bounds = container.getBoundingClientRect();
      const localX = event.clientX - bounds.left;
      const localY = event.clientY - bounds.top;
      zoomAt(target, state, state.scale * (event.deltaY < 0 ? 1.12 : 1 / 1.12), localX, localY);
    }, { passive: false });
    container.addEventListener("touchstart", event => {
      if (event.touches.length !== 2) return;
      state.pointer = null;
      container.classList.remove("vmest-chart-panning");
      state.pinch = { distance: distance(event.touches), scale: state.scale, x: state.x, y: state.y,
        center: midpoint(event.touches, container.getBoundingClientRect()) };
    }, { passive: true });
    container.addEventListener("touchmove", event => {
      if (event.touches.length !== 2 || !state.pinch) return;
      event.preventDefault();
      const nextScale = state.pinch.scale * distance(event.touches) / Math.max(1, state.pinch.distance);
      state.x = state.pinch.x; state.y = state.pinch.y;
      zoomAt(target, state, nextScale, ...midpoint(event.touches, container.getBoundingClientRect()));
    }, { passive: false });
    const clearPinch = event => { if (event.touches.length < 2) state.pinch = null; };
    container.addEventListener("touchend", clearPinch, { passive: true });
    container.addEventListener("touchcancel", clearPinch, { passive: true });

    zoomOut.addEventListener("click", () => zoomAt(target, state, state.scale - 0.25));
    zoomIn.addEventListener("click", () => zoomAt(target, state, state.scale + 0.25));
    reset.addEventListener("click", () => resetZoom(target, state));
    paint(target, state);
    return state;
  }

  function distance(touches) {
    return Math.hypot(touches[0].clientX - touches[1].clientX, touches[0].clientY - touches[1].clientY);
  }
  function midpoint(touches, bounds) {
    return [(touches[0].clientX + touches[1].clientX) / 2 - bounds.left,
      (touches[0].clientY + touches[1].clientY) / 2 - bounds.top];
  }
  function clamp(state, target) {
    const w = state.container.clientWidth || target.clientWidth;
    const h = state.container.clientHeight || target.clientHeight;
    const minX = Math.min(0, w - target.clientWidth * state.scale);
    const minY = Math.min(0, h - target.clientHeight * state.scale);
    state.x = Math.min(0, Math.max(minX, state.x));
    state.y = Math.min(0, Math.max(minY, state.y));
  }
  function paint(target, state) {
    target.style.transformOrigin = "top left";
    target.style.transform = `translate3d(${state.x}px,${state.y}px,0) scale(${state.scale})`;
    target.dataset.vmestScale = String(state.scale);
    target.style.willChange = state.scale > 1.001 ? "transform" : "";
    state.container.classList.toggle("vmest-chart-zoomed", state.scale > 1.001);
    const percent = state.container.querySelector(".vmest-chart-zoom");
    if (percent) percent.textContent = `${Math.round(state.scale * 100)}%`;
  }
  function zoomAt(target, state, desired, x = state.container.clientWidth / 2, y = state.container.clientHeight / 2) {
    const next = Math.min(3, Math.max(1, desired));
    const old = state.scale;
    if (Math.abs(next - old) < 0.001) return;
    const anchorX = (x - state.x) / old;
    const anchorY = (y - state.y) / old;
    state.scale = next;
    state.x = x - anchorX * next;
    state.y = y - anchorY * next;
    if (next === 1) state.x = state.y = 0;
    clamp(state, target);
    paint(target, state);
  }
  function resetZoom(target, state) {
    state.scale = 1; state.x = 0; state.y = 0; paint(target, state);
  }
  function announce(state, index) {
    const row = state.rows[index];
    if (row) announcer.textContent = `${state.label}, ${index + 1}/${state.rows.length}: ${row}`;
  }

  function attach(target, kind, args) {
    if (!target || !target.matches("canvas,svg.sector-pie-chart")) return;
    const panelTitle = target.closest(".panel")?.querySelector(".panel-title")?.textContent?.trim();
    const state = stateFor(target, panelTitle);
    if (!state) return;
    if (kind) {
      state.label = panelTitle || target.getAttribute("aria-label") || "Biểu đồ";
      state.rows = rowsFor(kind, args);
      state.index = Math.min(state.index, Math.max(0, state.rows.length - 1));
      state.container.querySelector(".vmest-chart-controls")?.setAttribute("aria-label", `Điều khiển ${state.label}`);
    }
    clamp(state, target);
    paint(target, state);
  }

  for (const kind of ["lineChart", "barChart", "scatterChart"]) {
    const original = window[kind];
    if (typeof original !== "function" || original.__vmestInteractive) continue;
    const wrapped = function (...args) {
      const target = document.getElementById(args[0]);
      const prior = target && states.get(target);
      if (prior) resetZoom(target, prior);
      const result = original.apply(this, args);
      attach(target, kind, args);
      return result;
    };
    wrapped.__vmestInteractive = true;
    window[kind] = wrapped;
  }
  document.querySelectorAll("canvas,.sector-pie-chart").forEach(target => attach(target));
  new MutationObserver(records => { for (const record of records) for (const node of record.addedNodes) { if (node.nodeType !== 1) continue; if (node.matches?.(".sector-pie-chart")) attach(node); node.querySelectorAll?.(".sector-pie-chart").forEach(target => attach(target)); } }).observe(document.body, {childList:true,subtree:true});
  // Dashboard sections are rendered on demand; wrap chart creators so later pages get controls.
  if (!reducedMotion) document.documentElement.classList.add("vmest-interactions-ready");
})();

