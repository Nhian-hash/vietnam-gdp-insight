/* Semi-real-time data version polling; keeps the current page and snapshot on errors. */
(() => {
  const hostApi = location.hostname === "vietnam-gdp-insight-api.onrender.com" ||
    (location.port === "8000" && ["http:", "https:"].includes(location.protocol));
  const base = hostApi ? "" : "https://vietnam-gdp-insight-api.onrender.com";
  const intervalMs = 5 * 60_000;
  const slowMs = 5_000;
  let running = false;
  let timer = null;
  let retryDelay = 15_000;
  const root = document.getElementById("data-sync-status");
  const label = root?.querySelector(".sync-label");
  const time = root?.querySelector(".sync-time");
  const retryButton = root?.querySelector(".sync-retry");
  const show = (state, text, when = "") => {
    if (!root) return;
    root.dataset.state = state;
    if (label) label.textContent = text;
    if (time) time.textContent = when;
    root.title = when ? `${text} · Kiểm tra gần nhất: ${when}` : text;
  };
  const timestamp = () => new Intl.DateTimeFormat("vi-VN", {hour: "2-digit", minute: "2-digit"}).format(new Date());
  async function request(path, signal) {
    const response = await fetch(`${base}/api/v1/${path}`, {cache: "no-store", signal, headers: {Accept: "application/json"}});
    if (!response.ok) {
      let serverDetail = "";
      try {
        const body = await response.json();
        if (typeof body.detail === "string") serverDetail = body.detail;
      } catch {}
      const message = response.status === 400
        ? "Yêu cầu đồng bộ chưa hợp lệ (HTTP 400)."
        : response.status === 503 || response.status === 502 || response.status === 504
          ? "Máy chủ tạm thời chưa sẵn sàng."
          : `Máy chủ phản hồi HTTP ${response.status}.`;
      const error = new Error(message);
      error.serverDetail = serverDetail;
      throw error;
    }
    return response.json();
  }
  async function check() {
    if (running || document.visibilityState === "hidden") return;
    running = true;
    clearTimeout(timer);
    let slow = false;
    const controller = new AbortController();
    const slowTimer = window.setTimeout(() => {
      slow = true;
      show("checking", "Máy chủ đang khởi động, vui lòng chờ…");
    }, slowMs);
    const timeout = window.setTimeout(() => controller.abort(), 30_000);
    try {
      show("checking", "Đang kiểm tra dữ liệu…");
      const status = await request("health", controller.signal);
      const localVersion = window.VmestDashboardData?.getVersion?.();
      if (status.data_version && status.data_version !== localVersion) {
        show("updating", "Đang đồng bộ dữ liệu mới…");
        const snapshot = await request("dashboard-data", controller.signal);
        if (snapshot.data_version !== status.data_version || !snapshot.data) {
          throw new Error("Phiên bản dữ liệu vừa thay đổi; sẽ kiểm tra lại.");
        }
        const applied = window.VmestDashboardData?.replace?.(snapshot.data);
        if (!applied) throw new Error("Không thể cập nhật dữ liệu trên trang.");
        show("ready", "Đã cập nhật dữ liệu", timestamp());
      } else {
        show("ready", "Dữ liệu đã cập nhật", timestamp());
      }
      retryDelay = intervalMs;
    } catch (error) {
      const detail = error?.name === "AbortError"
        ? (slow ? "Máy chủ khởi động quá lâu. Nhấn thử lại." : "Hết thời gian chờ. Nhấn thử lại.")
        : error?.message === "Yêu cầu đồng bộ chưa hợp lệ (HTTP 400)."
          ? "Yêu cầu đồng bộ chưa hợp lệ (400)."
          : error?.message === "Máy chủ tạm thời chưa sẵn sàng."
            ? "Máy chủ đang khởi động hoặc tạm thời chưa sẵn sàng."
            : `Chưa kết nối được máy chủ. ${String(error?.message || "")}`;
      show("error", detail);
      if (error?.serverDetail && root) root.title = `${detail} · Chi tiết máy chủ: ${error.serverDetail}`;
      retryDelay = Math.min(Math.max(15_000, retryDelay * 1.5), 120_000);
    } finally {
      clearTimeout(slowTimer);
      clearTimeout(timeout);
      running = false;
      timer = window.setTimeout(check, retryDelay);
    }
  }
  retryButton?.addEventListener("click", () => { clearTimeout(timer); retryDelay = 0; check(); });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") { clearTimeout(timer); check(); }
  });
  check();
})();

