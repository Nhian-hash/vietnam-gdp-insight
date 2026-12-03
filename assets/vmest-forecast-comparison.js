/* Separate view for the saved 2026–2030 model projections. It only reads copies from D. */
(() => {
  'use strict';

  const MODEL_ORDER = [
    'Naive_last_value',
    'Drift_mean_log_change',
    'Linear_log_trend',
    'GRU_logGDP',
    'LSTM_logGDP',
  ];
  const MODEL_META = {
    Naive_last_value: { label: 'Naive', color: '#3288e8' },
    Drift_mean_log_change: { label: 'Drift', color: '#f4a62a' },
    Linear_log_trend: { label: 'Xu hướng log tuyến tính', color: '#7856d8' },
    GRU_logGDP: { label: 'GRU', color: '#25b886' },
    LSTM_logGDP: { label: 'LSTM', color: '#e45a65' },
  };
  const YEARS = [2026, 2027, 2028, 2029, 2030];
  const SINGLE_ID = 'forecast-single-view';
  const COMPARE_ID = 'forecast-comparison-view';
  const SINGLE_BUTTON_ID = 'forecast-view-single-btn';
  const COMPARE_BUTTON_ID = 'forecast-view-compare-btn';
  let elements = null;
  let comparisonVisible = false;
  let resizeScheduled = false;

  const byId = (id) => document.getElementById(id);
  const isFiniteNumber = (value) => typeof value === 'number' && Number.isFinite(value);

  function getDataCopies() {
    let source = null;
    try {
      source = typeof D !== 'undefined' ? D : null;
    } catch (_) {
      source = null;
    }
    if (!source || !Array.isArray(source.forecast2030) || !Array.isArray(source.metricsByHorizon)) {
      return null;
    }
    return {
      forecastRows: source.forecast2030.map((row) => ({ ...row })),
      metricRows: source.metricsByHorizon.map((row) => ({ ...row })),
    };
  }

  function selectForecastRows(rows) {
    const selected = rows.filter((row) =>
      MODEL_ORDER.includes(row.model) &&
      YEARS.includes(Number(row.year)) &&
      isFiniteNumber(row.valueB)
    );
    const lookup = new Map();
    for (const row of selected) {
      const key = `${row.model}:${Number(row.year)}`;
      if (lookup.has(key)) return { error: 'Dữ liệu dự báo có bản ghi trùng; biểu đồ so sánh chưa được tải.' };
      lookup.set(key, row.valueB);
    }
    if (lookup.size !== 25 || MODEL_ORDER.some((model) => YEARS.some((year) => !lookup.has(`${model}:${year}`)))) {
      return { error: 'Dữ liệu dự báo chưa đủ 5 mô hình và 25 giá trị cho giai đoạn 2026–2030.' };
    }
    return { lookup };
  }

  function getBestModel(metricRows, horizon) {
    const rows = metricRows
      .filter((row) => Number(row.horizon) === horizon && MODEL_ORDER.includes(row.model) && isFiniteNumber(row.rmse))
      .sort((a, b) => a.rmse - b.rmse);
    return rows[0] || null;
  }

  function updateValidation(metricRows, selectedHorizon) {
    const best = getBestModel(metricRows, selectedHorizon);
    const winners = [1, 2, 3, 4, 5].map((horizon) => getBestModel(metricRows, horizon));
    const driftWinsAll = winners.length === 5 && winners.every((row) => row?.model === 'Drift_mean_log_change');
    const validation = elements.validation;
    if (!best) {
      validation.textContent = 'Chưa có đủ chỉ số RMSE để xếp hạng mô hình tại chân trời đang chọn.';
      validation.dataset.winner = '';
      return null;
    }
    validation.dataset.winner = best.model;
    const horizonN = Number(best.n);
    const sample = Number.isFinite(horizonN) ? `, ${horizonN} điểm kiểm thử` : '';
    const rmse = best.rmse.toLocaleString('vi-VN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    if (driftWinsAll) {
      validation.textContent = `Drift có RMSE thấp nhất ở cả 5 chân trời 1–5 năm trong backtest hiện có. Tại chân trời ${selectedHorizon} năm, RMSE là ${rmse} tỷ USD giá cố định 2015${sample}.`;
    } else {
      const label = MODEL_META[best.model]?.label || best.model;
      validation.textContent = `RMSE thấp nhất tại chân trời ${selectedHorizon} năm là ${label}: ${rmse} tỷ USD giá cố định 2015${sample}. Đường có RMSE thấp nhất được nhấn mạnh.`;
    }
    return best;
  }

  function renderLegend(best) {
    elements.legend.replaceChildren();
    for (const model of MODEL_ORDER) {
      const meta = MODEL_META[model];
      const item = document.createElement('span');
      item.className = 'forecast-comparison-legend-item';
      if (best?.model === model) item.classList.add('is-rmse-winner');
      const marker = document.createElement('i');
      marker.className = 'forecast-comparison-dot';
      marker.style.setProperty('--forecast-model-color', meta.color);
      marker.setAttribute('aria-hidden', 'true');
      const name = document.createElement('span');
      name.textContent = meta.label;
      item.append(marker, name);
      if (best?.model === model) {
        const badge = document.createElement('b');
        badge.className = 'forecast-comparison-winner-badge';
        badge.textContent = 'RMSE thấp nhất';
        item.appendChild(badge);
      }
      elements.legend.appendChild(item);
    }
  }

  function showMessage(message) {
    elements.message.textContent = message;
    elements.message.hidden = false;
    elements.validation.hidden = true;
    elements.legend.replaceChildren();
  }

  function renderComparison() {
    if (!comparisonVisible || !elements || elements.comparison.hidden) return;
    const copies = getDataCopies();
    if (!copies) {
      showMessage('Không tìm thấy dữ liệu dự báo đã nạp trong Dashboard.');
      return;
    }
    const { lookup, error } = selectForecastRows(copies.forecastRows);
    if (error) {
      showMessage(error);
      return;
    }
    if (!elements.canvas || typeof lineChart !== 'function') {
      showMessage('Thành phần vẽ biểu đồ chưa sẵn sàng. Biểu đồ gốc vẫn được giữ nguyên.');
      return;
    }
    if (elements.canvas.getBoundingClientRect().width < 80) return;

    const horizon = Number(elements.horizon?.value) || 1;
    const best = updateValidation(copies.metricRows, horizon);
    elements.validation.hidden = false;
    elements.message.hidden = true;
    renderLegend(best);

    const series = MODEL_ORDER.map((model) => ({
      name: MODEL_META[model].label,
      values: YEARS.map((year) => lookup.get(`${model}:${year}`)),
      color: MODEL_META[model].color,
      lineWidth: model === best?.model ? 4 : model === 'Drift_mean_log_change' ? 3.4 : 2.2,
    }));
    const axis = (value) => Number(value).toLocaleString('vi-VN', { maximumFractionDigits: 0 });
    try {
      lineChart('forecast-comparison-chart', YEARS.map(String), series, { min: 0, tick: axis });
    } catch (error) {
      showMessage('Chưa thể vẽ biểu đồ so sánh. Biểu đồ phân tích từng mô hình vẫn khả dụng.');
      console.error('[V-MEST] Forecast comparison chart failed:', error);
    }
  }

  function setMode(compare) {
    if (!elements) return;
    comparisonVisible = compare;
    elements.single.hidden = compare;
    elements.comparison.hidden = !compare;
    elements.modelSelect.hidden = compare;
    elements.singleButton.setAttribute('aria-pressed', String(!compare));
    elements.compareButton.setAttribute('aria-pressed', String(compare));
    if (compare) {
      requestAnimationFrame(renderComparison);
    } else if (typeof renderForecast === 'function') {
      // Redraw the preserved original canvas after it becomes visible again.
      requestAnimationFrame(() => renderForecast());
    }
  }

  function scheduleRedraw() {
    if (!comparisonVisible || resizeScheduled) return;
    resizeScheduled = true;
    requestAnimationFrame(() => {
      resizeScheduled = false;
      renderComparison();
    });
  }

  function init() {
    elements = {
      single: byId(SINGLE_ID),
      comparison: byId(COMPARE_ID),
      singleButton: byId(SINGLE_BUTTON_ID),
      compareButton: byId(COMPARE_BUTTON_ID),
      modelSelect: byId('forecast-model'),
      horizon: byId('backtest-horizon'),
      canvas: byId('forecast-comparison-chart'),
      legend: byId('forecast-comparison-legend'),
      validation: byId('forecast-comparison-validation'),
      message: byId('forecast-comparison-message'),
    };
    if (Object.values(elements).some((value) => !value)) return;
    elements.singleButton.addEventListener('click', () => setMode(false));
    elements.compareButton.addEventListener('click', () => setMode(true));
    elements.horizon.addEventListener('change', scheduleRedraw);
    window.addEventListener('resize', scheduleRedraw, { passive: true });
    const trainingSection = byId('models');
    if (trainingSection && typeof MutationObserver !== 'undefined') {
      new MutationObserver(() => {
        if (trainingSection.classList.contains('active')) scheduleRedraw();
      }).observe(trainingSection, { attributes: true, attributeFilter: ['class'] });
    }
    if (typeof MutationObserver !== 'undefined') {
      new MutationObserver(scheduleRedraw).observe(document.body, { attributes: true, attributeFilter: ['class'] });
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
  else init();
})();
