(() => {
  "use strict";

  const dataset = window.VMEST_NOWCAST || {};
  const byId = (id) => document.getElementById(id);
  const number = (value, digits = 2) => Number(value).toLocaleString("vi-VN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });

  function setText(id, value) {
    const element = byId(id);
    if (element) element.textContent = value ?? "—";
  }

  function renderMetricsTable() {
    const target = byId("nowcast-metrics-table");
    if (!target) return;
    const summaries = dataset.metrics_by_information_months || [];
    if (!summaries.length) {
      target.innerHTML = "<div class=\"nowcast-empty\">Chưa có kết quả backtest nowcast.</div>";
      return;
    }
    target.innerHTML = `<table class="table"><thead><tr><th>Thông tin trong quý</th><th>Số điểm kiểm thử</th><th>Ridge MAE</th><th>Ridge RMSE</th><th>Seasonal Naive MAE</th><th>Seasonal Naive RMSE</th><th>Đánh giá</th></tr></thead><tbody>${summaries.map((row) => {
      const n = Number(row.model_metrics?.n || 0);
      const modelRMSE = row.model_metrics?.rmse_pp;
      const baseRMSE = row.benchmark_metrics?.rmse_pp;
      const enough = n >= Number(dataset.thresholds?.minimum_backtest_origins || 20);
      const won = Number.isFinite(modelRMSE) && Number.isFinite(baseRMSE) && modelRMSE < baseRMSE;
      const assessment = !enough ? "Ít điểm kiểm thử" : (won ? "Ridge thấp sai số hơn" : "Seasonal Naive thấp sai số hơn");
      return `<tr><td>${row.information_months} tháng</td><td>${n}</td><td>${Number.isFinite(row.model_metrics?.mae_pp) ? number(row.model_metrics.mae_pp) + " điểm %" : "—"}</td><td>${Number.isFinite(modelRMSE) ? number(modelRMSE) + " điểm %" : "—"}</td><td>${Number.isFinite(row.benchmark_metrics?.mae_pp) ? number(row.benchmark_metrics.mae_pp) + " điểm %" : "—"}</td><td>${Number.isFinite(baseRMSE) ? number(baseRMSE) + " điểm %" : "—"}</td><td><span class="nowcast-status ${!enough ? "limited" : won ? "better" : "neutral"}">${assessment}</span></td></tr>`;
    }).join("")}</tbody></table>`;
  }

  function renderMethodNote() {
    const note = byId("nowcast-method-note");
    if (!note) return;
    const threeMonth = (dataset.metrics_by_information_months || []).find((row) => Number(row.information_months) === 3);
    const n = Number(threeMonth?.model_metrics?.n || 0);
    const threshold = Number(dataset.thresholds?.minimum_backtest_origins || 20);
    const coverageNote = n < threshold
      ? `Mốc 3 tháng hiện có ${n} điểm kiểm thử, thấp hơn ngưỡng ${threshold}; chỉ xem tham khảo.`
      : `Mốc 3 tháng có ${n} điểm kiểm thử.`;
    note.textContent = `Mục tiêu là tốc độ tăng GDP thực quý so với cùng kỳ, không phải mức GDP quý. MAE và RMSE tính bằng điểm phần trăm; không dùng MAPE cho chuỗi tốc độ tăng. Backtest mô phỏng theo ngày công bố NSO, nhưng trang lịch sử có thể đã được hiệu chỉnh và sai số giữa các quý có thể phụ thuộc nhau. Kết quả nowcast là ước tính mô hình, không phải số liệu GDP chính thức. Nguồn NSO được kiểm tra tự động mỗi 6 giờ; kết quả chỉ cập nhật sau khi quy trình xử lý hoàn tất. ${coverageNote}`;
  }

  function renderChart() {
    const horizon = Number(byId("nowcast-information-months")?.value || 2);
    const rows = (dataset.backtest || []).filter((row) => Number(row.information_months) === horizon);
    const labels = rows.map((row) => row.period.replace("-Q", " Q"));
    const series = [
      { name: "GDP thực tế", values: rows.map((row) => Number(row.actual_growth_yoy_pct)), color: "#3288e8" },
      { name: "Ridge đa biến", values: rows.map((row) => Number(row.ridge_nowcast_growth_yoy_pct)), color: "#25b886" },
      { name: "Seasonal Naive", values: rows.map((row) => Number(row.seasonal_naive_growth_yoy_pct)), color: "#f4a62a" },
    ];
    if (typeof window.lineChart === "function") {
      window.lineChart("quarterly-nowcast-chart", labels, series, {
        tick: (value) => number(value, 1) + "%",
      });
    }

    const summary = (dataset.metrics_by_information_months || []).find((row) => Number(row.information_months) === horizon);
    const insight = byId("nowcast-quick-insight");
    if (!insight) return;
    if (!summary || Number(summary.model_metrics?.n || 0) === 0) {
      insight.textContent = `Chưa đủ dữ liệu để đánh giá nowcast sau ${horizon} tháng thông tin.`;
      return;
    }
    const n = Number(summary.model_metrics.n);
    const modelRMSE = Number(summary.model_metrics.rmse_pp);
    const baseRMSE = Number(summary.benchmark_metrics.rmse_pp);
    const threshold = Number(dataset.thresholds?.minimum_backtest_origins || 20);
    const differencePct = Number.isFinite(baseRMSE) && baseRMSE > 0 ? (baseRMSE - modelRMSE) / baseRMSE * 100 : null;
    const comparison = Number.isFinite(differencePct)
      ? (differencePct > 0
        ? `RMSE Ridge thấp hơn Seasonal Naive ${number(differencePct, 1)}%.`
        : `RMSE Ridge cao hơn Seasonal Naive ${number(Math.abs(differencePct), 1)}%.`)
      : "Chưa đủ chỉ số để đối chiếu hai phương pháp.";
    insight.innerHTML = `<strong>${horizon} tháng thông tin · ${n} điểm kiểm thử</strong><p>${comparison}</p><p>RMSE Ridge ${number(modelRMSE)} điểm %, Seasonal Naive ${number(baseRMSE)} điểm %.</p>${n < threshold ? `<span class="nowcast-status limited">Chưa đạt ngưỡng ${threshold} điểm; chỉ xem tham khảo.</span>` : ""}`;
  }

  function renderLatest() {
    const latest = dataset.latest_nowcast;
    if (!latest || !dataset.integration_eligible) {
      setText("nowcast-latest-period", "Chưa đủ điều kiện tạo nowcast");
      setText("nowcast-latest-value", "—");
      setText("nowcast-latest-status", "Cần thêm dữ liệu công bố hoặc kết quả kiểm định");
      setText("nowcast-benchmark-value", "—");
      setText("nowcast-latest-delta", "—");
      setText("nowcast-information-count", "—");
      setText("nowcast-as-of", "—");
      return;
    }
    const periodMatch = String(latest.period).match(/^(\d{4})-Q([1-4])$/);
    const quarterLabel = periodMatch ? `Quý ${["", "I", "II", "III", "IV"][Number(periodMatch[2])]}/${periodMatch[1]}` : latest.period;
    setText("nowcast-latest-period", `GDP ${quarterLabel}`);
    setText("nowcast-latest-value", number(latest.growth_yoy_pct) + "%");
    setText("nowcast-latest-status", latest.target_status || "Ước tính của mô hình; không phải số liệu chính thức");
    if (Number.isFinite(latest.seasonal_naive_growth_yoy_pct)) {
      setText("nowcast-benchmark-value", number(latest.seasonal_naive_growth_yoy_pct) + "%");
      const delta = latest.growth_yoy_pct - latest.seasonal_naive_growth_yoy_pct;
      setText("nowcast-latest-delta", `${delta >= 0 ? "+" : ""}${number(delta)} điểm % so với Seasonal Naive`);
    }
    setText("nowcast-information-count", `${latest.information_months} tháng dữ liệu`);
    setText("nowcast-as-of", `Nguồn công bố đến ${latest.as_of}`);
  }

  function downloadResults() {
    const rows = dataset.backtest || [];
    const header = ["quarter", "information_months", "cutoff_date", "actual_growth_yoy_pct", "ridge_nowcast_growth_yoy_pct", "seasonal_naive_growth_yoy_pct", "feature_count", "training_quarters"];
    const lines = [header.join(","), ...rows.map((row) => header.map((key) => JSON.stringify(row[key] ?? "")).join(","))];
    const blob = new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "backtest_nowcast_gdp_quy.csv";
    anchor.click();
    URL.revokeObjectURL(url);
  }

  function render() {
    renderLatest();
    renderMetricsTable();
    renderChart();
    renderMethodNote();
  }

  byId("nowcast-information-months")?.addEventListener("change", renderChart);
  byId("download-quarterly-nowcast")?.addEventListener("click", downloadResults);
  document.querySelector('[data-page="models"]')?.addEventListener("click", () => requestAnimationFrame(render));
  document.addEventListener("DOMContentLoaded", () => {
    if (location.hash === "#models") requestAnimationFrame(render);
  }, { once: true });
  window.VmestNowcast = { render };
})();
