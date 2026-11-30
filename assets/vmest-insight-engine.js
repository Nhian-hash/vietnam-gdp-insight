/* Deterministic, presentation-only descriptions of the chart snapshots currently rendered. */
(function (root) {
  'use strict';

  var numberFormat = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 });
  var cardByCanvas = typeof WeakMap === 'function' ? new WeakMap() : null;
  var refreshQueued = false;
  var reduceMotion = false;

  function finite(value) {
    return typeof value === 'number' && Number.isFinite(value);
  }

  function number(value) {
    return finite(value) ? numberFormat.format(value) : 'Chưa có dữ liệu';
  }

  function chartLabel(label) {
    return String(label == null ? '' : label).trim();
  }

  function validPoints(series, labels) {
    var values = Array.isArray(series && series.values) ? series.values : [];
    var points = [];
    for (var i = 0; i < values.length; i += 1) {
      if (!finite(values[i])) continue;
      points.push({ index: i, label: chartLabel(labels && labels[i]), value: values[i] });
    }
    return points;
  }

  function isRateSeries(name, title) {
    return /%|điểm phần trăm|tăng trưởng|lạm phát|tỷ lệ|share|growth/i.test(String(name || '') + ' ' + String(title || ''));
  }

  function changeText(seriesName, title, first, last) {
    var delta = last.value - first.value;
    var direction = Math.abs(delta) < 1e-10 ? 'không đổi' : delta > 0 ? 'tăng' : 'giảm';
    var amount = number(Math.abs(delta));
    var unit = isRateSeries(seriesName, title) ? 'điểm phần trăm' : 'đơn vị hiển thị';
    var fromTo = (first.label ? ' từ kỳ ' + first.label : '') + ' đến ' + (last.label || 'kỳ cuối');
    if (direction === 'không đổi') {
      return String(seriesName || 'Chuỗi dữ liệu') + ' ' + direction + fromTo + ' (giá trị ' + number(last.value) + ').';
    }
    return String(seriesName || 'Chuỗi dữ liệu') + ' ' + direction + fromTo + ', chênh ' + amount + ' ' + unit + '.';
  }

  function quartile(sorted, fraction) {
    if (!sorted.length) return null;
    var position = (sorted.length - 1) * fraction;
    var low = Math.floor(position);
    var high = Math.ceil(position);
    if (low === high) return sorted[low];
    return sorted[low] + (sorted[high] - sorted[low]) * (position - low);
  }

  /* Outliers are flagged only with >= 8 observations using the conventional 1.5×IQR fences. */
  function iqrOutlier(points) {
    if (!Array.isArray(points) || points.length < 8) return null;
    var sorted = points.map(function (point) { return point.value; }).sort(function (a, b) { return a - b; });
    var q1 = quartile(sorted, 0.25);
    var q3 = quartile(sorted, 0.75);
    var iqr = q3 - q1;
    if (!finite(iqr) || iqr <= 0) return null;
    var low = q1 - 1.5 * iqr;
    var high = q3 + 1.5 * iqr;
    var found = points.filter(function (point) { return point.value < low || point.value > high; });
    if (!found.length) return null;
    found.sort(function (a, b) {
      var distanceA = Math.max(low - a.value, a.value - high, 0);
      var distanceB = Math.max(low - b.value, b.value - high, 0);
      return distanceB - distanceA;
    });
    return found[0];
  }

  function average(values) {
    var valid = values.filter(finite);
    if (!valid.length) return null;
    return valid.reduce(function (sum, value) { return sum + value; }, 0) / valid.length;
  }

  function pearson(points) {
    if (!Array.isArray(points) || points.length < 3) return null;
    var mx = average(points.map(function (p) { return p.x; }));
    var my = average(points.map(function (p) { return p.y; }));
    var numerator = 0, xx = 0, yy = 0;
    points.forEach(function (p) {
      var dx = p.x - mx, dy = p.y - my;
      numerator += dx * dy;
      xx += dx * dx;
      yy += dy * dy;
    });
    if (xx <= 0 || yy <= 0) return null;
    return numerator / Math.sqrt(xx * yy);
  }

  /* Descriptive correlation bands: |r| < .2 very weak, < .4 weak, < .6 moderate, < .8 strong, otherwise very strong. */
  function correlationStrength(value) {
    var magnitude = Math.abs(value);
    if (magnitude < 0.2) return 'rất yếu';
    if (magnitude < 0.4) return 'yếu';
    if (magnitude < 0.6) return 'trung bình';
    if (magnitude < 0.8) return 'mạnh';
    return 'rất mạnh';
  }

  function analyzeScatter(snapshot, title) {
    var points = (Array.isArray(snapshot.points) ? snapshot.points : []).filter(function (p) {
      return p && finite(p.x) && finite(p.y);
    });
    if (points.length < 3) return [];
    var r = finite(snapshot.pearson) ? snapshot.pearson : pearson(points);
    var lines = [];
    if (finite(r)) {
      lines.push('Trong ' + points.length + ' cặp quan sát' + (title ? ' của phép so sánh “' + title + '”' : '') + ', Pearson r = ' + number(r) + ', mức liên hệ tuyến tính mô tả ' + correlationStrength(r) + '.');
    } else {
      lines.push('Có ' + points.length + ' cặp quan sát hợp lệ' + (title ? ' cho “' + title + '”' : '') + '; hệ số Pearson không xác định khi một biến không có độ biến thiên.');
    }
    if (finite(snapshot.spearman)) lines.push('Spearman ρ = ' + number(snapshot.spearman) + ' trên cùng mẫu; các hệ số chỉ mô tả liên hệ, không kết luận quan hệ nhân quả.');
    var years = points.map(function (p) { return finite(p.year) ? p.year : null; }).filter(finite);
    if (years.length) lines.push('Khoảng thời gian được thể hiện: ' + Math.min.apply(null, years) + '–' + Math.max.apply(null, years) + '.');
    else lines.push('Kết quả được tính từ các điểm đang hiển thị; đây là mô tả trong mẫu.');
    return lines.slice(0, 3);
  }

  function analyzeBar(snapshot, title) {
    var labels = Array.isArray(snapshot.labels) ? snapshot.labels : [];
    var series = snapshot.series && snapshot.series[0] ? snapshot.series[0] : { name: 'Giá trị', values: [] };
    var values = Array.isArray(series.values) ? series.values : [];
    var rows = [];
    for (var i = 0; i < values.length; i += 1) {
      if (finite(values[i])) rows.push({ label: chartLabel(labels[i]) || 'Mục ' + (i + 1), value: values[i] });
    }
    if (!rows.length) return [];
    var metricName = String(series.name || title || '');
    var isErrorMetric = /MAPE|sMAPE|MAE|RMSE|MASE|sai số/i.test(metricName + ' ' + String(title || ''));
    var sorted = rows.slice().sort(function (a, b) { return isErrorMetric ? a.value - b.value : b.value - a.value; });
    var best = sorted[0];
    var tied = sorted.filter(function (row) { return Math.abs(row.value - best.value) < 1e-10; });
    var result = [];
    if (isErrorMetric) {
      result.push('Theo ' + metricName + (title ? ' đang chọn ở “' + title + '”' : '') + ', giá trị thấp nhất là ' + number(best.value) + ' tại ' + tied.map(function (x) { return x.label; }).join(', ') + '.');
      if (sorted.length > tied.length) {
        var next = sorted[tied.length];
        result.push('Mức kế tiếp là ' + number(next.value) + ' tại ' + next.label + '; chênh lệch với mức thấp nhất ' + number(Math.abs(next.value - best.value)) + ' đơn vị chỉ số.');
      }
    } else {
      var maxValue = Math.max.apply(null, rows.map(function (row) { return row.value; }));
      var minValue = Math.min.apply(null, rows.map(function (row) { return row.value; }));
      var maxRows = rows.filter(function (row) { return Math.abs(row.value - maxValue) < 1e-10; });
      var minRows = rows.filter(function (row) { return Math.abs(row.value - minValue) < 1e-10; });
      result.push('Mức cao nhất là ' + number(maxValue) + ' tại ' + maxRows.map(function (x) { return x.label; }).join(', ') + '; mức thấp nhất là ' + number(minValue) + ' tại ' + minRows.map(function (x) { return x.label; }).join(', ') + '.');
      result.push('Biên độ giữa hai mức là ' + number(maxValue - minValue) + ' đơn vị hiển thị' + (rows.some(function (row) { return row.value < 0; }) ? '; biểu đồ có giá trị âm.' : '.'));
    }
    var outlier = iqrOutlier(rows);
    if (outlier && result.length < 3) result.push('Giá trị tại ' + outlier.label + ' nằm ngoài ngưỡng 1,5×IQR của mẫu; đây là cờ thống kê mô tả, không phải kết luận dữ liệu sai.');
    return result.slice(0, 3);
  }

  function analyzeLine(snapshot, title) {
    var labels = Array.isArray(snapshot.labels) ? snapshot.labels : [];
    var allSeries = Array.isArray(snapshot.series) ? snapshot.series : [];
    var series = allSeries.filter(function (item) {
      return !/cận dưới p80|cận trên p80/i.test(String(item && item.name || ''));
    });
    var lines = [];
    var hasForecastBand = snapshot.band && Array.isArray(snapshot.band.lower) && Array.isArray(snapshot.band.upper);
    var capacity = hasForecastBand ? 3 : 3;

    series.slice(0, capacity).forEach(function (item) {
      var points = validPoints(item, labels);
      if (!points.length) return;
      if (points.length >= 2) lines.push(changeText(item.name, title, points[0], points[points.length - 1]));
      else lines.push(String(item.name || 'Chuỗi dữ liệu') + ' có một quan sát hợp lệ: ' + number(points[0].value) + (points[0].label ? ' tại ' + points[0].label : '') + '.');
    });

    if (hasForecastBand && lines.length < 4) {
      var lower = snapshot.band.lower, upper = snapshot.band.upper, latest = null;
      for (var i = Math.min(lower.length, upper.length, labels.length) - 1; i >= 0; i -= 1) {
        if (finite(lower[i]) && finite(upper[i]) && upper[i] >= lower[i]) {
          latest = { label: chartLabel(labels[i]), width: upper[i] - lower[i] };
          break;
        }
      }
      if (latest) lines.push('Tại ' + (latest.label || 'kỳ cuối') + ', dải dự báo P80 đang hiển thị rộng ' + number(latest.width) + ' đơn vị GDP; đây là độ rộng dải, không phải kiểm định độ bao phủ.');
    }

    if (lines.length < 3) {
      var flagged = null;
      for (var s = 0; s < series.length && !flagged; s += 1) flagged = iqrOutlier(validPoints(series[s], labels));
      if (flagged) lines.push('Quan sát tại ' + (flagged.label || 'một kỳ trong chuỗi') + ' nằm ngoài ngưỡng 1,5×IQR; chỉ nhận diện vị trí thống kê mô tả, không xác định nguyên nhân.');
    }
    if (!lines.length) return [];
    if (lines.length === 1) {
      var points = validPoints(series[0], labels);
      var values = points.map(function (point) { return point.value; });
      if (values.length) lines.push('Khoảng giá trị quan sát: ' + number(Math.min.apply(null, values)) + ' đến ' + number(Math.max.apply(null, values)) + '.');
    }
    return lines.slice(0, 4);
  }

  function analyzePie(items) {
    var valid = (Array.isArray(items) ? items : []).filter(function (item) {
      return item && typeof item.label === 'string' && finite(item.value) && item.value >= 0;
    });
    if (!valid.length) return [];
    var total = valid.reduce(function (sum, item) { return sum + item.value; }, 0);
    var max = Math.max.apply(null, valid.map(function (item) { return item.value; }));
    var min = Math.min.apply(null, valid.map(function (item) { return item.value; }));
    var largest = valid.filter(function (item) { return Math.abs(item.value - max) < 1e-10; });
    var smallest = valid.filter(function (item) { return Math.abs(item.value - min) < 1e-10; });
    var result = [
      'Tỷ trọng lớn nhất là ' + largest.map(function (item) { return item.label + ' (' + number(item.value) + '%)'; }).join(', ') + '.',
      'Tỷ trọng nhỏ nhất là ' + smallest.map(function (item) { return item.label + ' (' + number(item.value) + '%)'; }).join(', ') + '.'
    ];
    var topThree = valid.slice().sort(function (a, b) { return b.value - a.value; }).slice(0, 3).reduce(function (sum, item) { return sum + item.value; }, 0);
    if (valid.length >= 3 && total > 0) result.push('Ba nhóm có tỷ trọng cao nhất cộng lại chiếm ' + number(topThree) + '% theo biểu đồ.');
    return result;
  }

  function analyzeQuality(quality, catalog, version) {
    var checks = Array.isArray(quality) ? quality : [];
    var datasets = Array.isArray(catalog) ? catalog : [];
    if (!checks.length && !datasets.length) return [];
    var passed = checks.filter(function (row) { return row && row.status === 'dat'; }).length;
    var duplicateCount = checks.reduce(function (sum, row) { return sum + (finite(row && row.duplicates) ? row.duplicates : 0); }, 0);
    var missingKeyCount = checks.reduce(function (sum, row) { return sum + (finite(row && row.missingKey) ? row.missingKey : 0); }, 0);
    var missingCount = checks.reduce(function (sum, row) { return sum + (finite(row && row.missing) ? row.missing : 0); }, 0);
    var result = [];
    if (datasets.length) result.push('Danh mục phiên hiện tại có ' + datasets.length + ' mục dữ liệu' + (version ? '; phiên bản ' + String(version) : '') + '.');
    if (checks.length) result.push('Trong ' + checks.length + ' mục được kiểm tra, ' + passed + ' đạt và ' + (checks.length - passed) + ' có trạng thái cần xem lại.');
    if (checks.length) result.push('Bảng kiểm kê ghi nhận ' + duplicateCount + ' khóa trùng, ' + missingKeyCount + ' khóa thiếu và ' + missingCount + ' ô thiếu; đây là tổng theo báo cáo chất lượng đang nạp.');
    return result.slice(0, 3);
  }

  function analyzeChartData(snapshot) {
    if (!snapshot || typeof snapshot !== 'object') return [];
    if (snapshot.kind === 'scatter') return analyzeScatter(snapshot, snapshot.title || '');
    if (snapshot.kind === 'pie') return analyzePie(snapshot.items);
    if (snapshot.kind === 'quality') return analyzeQuality(snapshot.quality, snapshot.catalog, snapshot.version);
    if (snapshot.kind === 'bar') return analyzeBar(snapshot, snapshot.title || '');
    if (snapshot.kind === 'line') return analyzeLine(snapshot, snapshot.title || '');
    return [];
  }

  function numberRuns(text) {
    var pattern = /[+-]?\d+(?:[.,]\d+)*(?:×IQR)?/g;
    var cursor = 0, match;
    while ((match = pattern.exec(text)) !== null) {
      if (match.index > cursor) this.appendChild(document.createTextNode(text.slice(cursor, match.index)));
      var strong = document.createElement('strong');
      strong.textContent = match[0];
      this.appendChild(strong);
      cursor = pattern.lastIndex;
    }
    if (cursor < text.length) this.appendChild(document.createTextNode(text.slice(cursor)));
  }

  function makeCard(title) {
    var card = document.createElement('section');
    card.className = 'vmest-insight-card vmest-chart-insight-card';
    card.setAttribute('aria-label', title || 'Nhận định biểu đồ');
    card.setAttribute('data-vmest-auto-insight', '');
    var heading = document.createElement('div');
    heading.className = 'vmest-insight-heading';
    var icon = document.createElement('span');
    icon.className = 'vmest-insight-icon';
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = '↗';
    var h = document.createElement('h3');
    h.className = 'vmest-insight-title';
    h.textContent = 'Nhận định biểu đồ';
    heading.appendChild(icon);
    heading.appendChild(h);
    var body = document.createElement('div');
    body.className = 'vmest-insight-content';
    var list = document.createElement('ul');
    body.appendChild(list);
    var source = document.createElement('p');
    source.className = 'vmest-insight-source';
    source.textContent = 'Tự động tạo từ dữ liệu biểu đồ đang hiển thị · nhận xét mô tả, không suy luận nhân quả.';
    card.appendChild(heading);
    card.appendChild(body);
    card.appendChild(source);
    card.__body = body;
    return card;
  }

  function renderCard(canvas, snapshot) {
    if (!canvas || !snapshot || !canvas.id) return;
    var card = cardByCanvas && cardByCanvas.get(canvas);
    if (!card || !card.isConnected) {
      card = makeCard(snapshot.title || '');
      if (cardByCanvas) cardByCanvas.set(canvas, card);
    }
    card.setAttribute('data-vmest-insight-for', canvas.id);
    var panel = canvas.closest ? canvas.closest('.panel') : null;
    var titleNode = panel && panel.querySelector ? panel.querySelector('.panel-title') : null;
    var title = titleNode ? titleNode.textContent.trim() : '';
    snapshot.title = title || snapshot.title || canvas.getAttribute('aria-label') || canvas.id;
    var statements = analyzeChartData(snapshot);
    var body = card.__body;
    body.replaceChildren();
    if (!statements.length) {
      var status = document.createElement('p');
      status.className = 'vmest-insight-status';
      status.textContent = 'Chưa đủ dữ liệu hợp lệ để tạo nhận định cho biểu đồ này.';
      body.appendChild(status);
    } else {
      var list = document.createElement('ul');
      statements.forEach(function (sentence, index) {
        var li = document.createElement('li');
        li.style.setProperty('--vmest-insight-delay', Math.min(index, 3) * 45 + 'ms');
        numberRuns.call(li, sentence);
        list.appendChild(li);
      });
      body.appendChild(list);
    }
    var wrap = canvas.closest ? canvas.closest('.chart-wrap') : null;
    var anchor = wrap || canvas;
    if (anchor.parentNode && card.parentNode !== anchor.parentNode) anchor.insertAdjacentElement('afterend', card);
    else if (anchor.parentNode && card.previousElementSibling !== anchor) anchor.insertAdjacentElement('afterend', card);
    card.classList.remove('vmest-insight-enter');
    if (!reduceMotion && typeof card.animate === 'function') {
      card.animate([{ opacity: 0, transform: 'translateY(5px)' }, { opacity: 1, transform: 'translateY(0)' }], { duration: 260, easing: 'cubic-bezier(.22,1,.36,1)' });
    }
  }

  function scheduleRender(canvas) {
    if (!canvas) return;
    if (typeof root.requestAnimationFrame === 'function') root.requestAnimationFrame(function () {
      renderCard(canvas, canvas.__vmestInsightSnapshot);
    });
    else renderCard(canvas, canvas.__vmestInsightSnapshot);
  }

  function snapshotLine(id, labels, series, opts) {
    return {
      kind: 'line',
      labels: Array.isArray(labels) ? labels.slice() : [],
      series: (Array.isArray(series) ? series : []).map(function (item) {
        return { name: String(item && item.name || 'Giá trị'), values: Array.isArray(item && item.values) ? item.values.slice() : [] };
      }),
      band: opts && opts.band ? {
        lower: Array.isArray(opts.band.lower) ? opts.band.lower.slice() : [],
        upper: Array.isArray(opts.band.upper) ? opts.band.upper.slice() : []
      } : null
    };
  }

  function snapshotBar(id, labels, values, opts) {
    return {
      kind: 'bar',
      labels: Array.isArray(labels) ? labels.slice() : [],
      series: [{ name: String(opts && opts.series || 'Giá trị'), values: Array.isArray(values) ? values.slice() : [] }]
    };
  }

  function wrapChart(name, kind) {
    var original = root[name];
    if (typeof original !== 'function' || original.__vmestInsightWrapped) return false;
    var wrapped = function (id) {
      var args = Array.prototype.slice.call(arguments);
      var canvas = document.getElementById(id);
      if (canvas) {
        canvas.__vmestInsightSnapshot = kind === 'line'
          ? snapshotLine(id, args[1], args[2], args[3])
          : snapshotBar(id, args[1], args[2], args[3]);
      }
      var result = original.apply(this, args);
      if (canvas) scheduleRender(canvas);
      return result;
    };
    wrapped.__vmestInsightWrapped = true;
    wrapped.__vmestInsightOriginal = original;
    root[name] = wrapped;
    return true;
  }

  function correlationSnapshot(id, pair) {
    return {
      kind: 'scatter',
      title: String(pair && pair.title || ''),
      points: (Array.isArray(pair && pair.points) ? pair.points : []).map(function (point) {
        return { year: point && point.year, x: point && point.x, y: point && point.y };
      }),
      pearson: pair && pair.pearson,
      spearman: pair && pair.spearman,
      n: pair && pair.n
    };
  }

  function wrapScatter() {
    var original = root.scatterChart;
    if (typeof original !== 'function' || original.__vmestInsightWrapped) return false;
    var wrapped = function (id, pair) {
      var canvas = document.getElementById(id);
      if (canvas) canvas.__vmestInsightSnapshot = correlationSnapshot(id, pair);
      var result = original.apply(this, arguments);
      if (canvas) scheduleRender(canvas);
      return result;
    };
    wrapped.__vmestInsightWrapped = true;
    wrapped.__vmestInsightOriginal = original;
    root.scatterChart = wrapped;
    return true;
  }

  function parseVnNumber(text) {
    var clean = String(text || '').replace(/%/g, '').replace(/\s/g, '');
    if (clean.indexOf(',') >= 0) clean = clean.replace(/\./g, '').replace(',', '.');
    else clean = clean.replace(/,/g, '');
    var value = Number(clean);
    return Number.isFinite(value) ? value : null;
  }

  function pieItems() {
    var host = document.getElementById('sector-pie');
    if (!host) return [];
    return Array.prototype.map.call(host.querySelectorAll('.sector-pie-item'), function (row) {
      var label = row.querySelector('.sector-pie-label');
      var value = row.querySelector('.sector-pie-value');
      return { label: label ? label.textContent.trim() : '', value: value ? parseVnNumber(value.textContent) : null };
    });
  }

  function renderPieInsight() {
    var host = document.getElementById('sector-pie');
    if (!host) return;
    var items = pieItems();
    var snapshot = { kind: 'pie', items: items };
    var card = host.parentNode && host.parentNode.querySelector('[data-vmest-insight-for="sector-pie"]');
    if (!card || !card.isConnected) card = makeCard('Cơ cấu GDP theo ngành');
    card.setAttribute('data-vmest-insight-for', 'sector-pie');
    var panel = host.closest ? host.closest('.panel') : null;
    var titleNode = panel && panel.querySelector ? panel.querySelector('.panel-title') : null;
    snapshot.title = titleNode ? titleNode.textContent.trim() : 'Cơ cấu GDP theo ngành';
    var body = card.__body;
    body.replaceChildren();
    var statements = analyzeChartData(snapshot);
    if (!statements.length) {
      var status = document.createElement('p');
      status.className = 'vmest-insight-status';
      status.textContent = 'Chưa đủ dữ liệu hợp lệ để nhận định cơ cấu.';
      body.appendChild(status);
    } else {
      var list = document.createElement('ul');
      statements.forEach(function (sentence, index) {
        var li = document.createElement('li');
        li.style.setProperty('--vmest-insight-delay', Math.min(index, 3) * 45 + 'ms');
        numberRuns.call(li, sentence);
        list.appendChild(li);
      });
      body.appendChild(list);
    }
    var anchor = host;
    if (anchor.parentNode && card.parentNode !== anchor.parentNode) anchor.insertAdjacentElement('afterend', card);
    else if (anchor.parentNode && card.previousElementSibling !== anchor) anchor.insertAdjacentElement('afterend', card);
  }

  function getData() {
    try { return D; } catch (error) { return null; }
  }

  function renderQualityInsight() {
    var host = document.getElementById('data-quality-summary');
    if (!host) return;
    var data = getData();
    var snapshot = {
      kind: 'quality',
      quality: data && data.quality,
      catalog: data && data.catalog,
      version: data && data.version && (data.version.id || data.version.label || '')
    };
    var card = host.parentNode && host.parentNode.querySelector('[data-vmest-insight-for="data-quality"]');
    if (!card || !card.isConnected) card = makeCard('Chất lượng dữ liệu');
    card.setAttribute('data-vmest-insight-for', 'data-quality');
    var body = card.__body;
    body.replaceChildren();
    var statements = analyzeChartData(snapshot);
    if (!statements.length) {
      var status = document.createElement('p');
      status.className = 'vmest-insight-status';
      status.textContent = 'Chưa có thông tin kiểm kê chất lượng trong phiên dữ liệu này.';
      body.appendChild(status);
    } else {
      var list = document.createElement('ul');
      statements.forEach(function (sentence, index) {
        var li = document.createElement('li');
        li.style.setProperty('--vmest-insight-delay', Math.min(index, 3) * 45 + 'ms');
        numberRuns.call(li, sentence);
        list.appendChild(li);
      });
      body.appendChild(list);
    }
    if (host.parentNode && card.parentNode !== host.parentNode) host.insertAdjacentElement('afterend', card);
    else if (host.parentNode && card.previousElementSibling !== host) host.insertAdjacentElement('afterend', card);
  }

  function wrapRefresh(name, callback) {
    var original = root[name];
    if (typeof original !== 'function' || original.__vmestInsightRefreshWrapped) return false;
    var wrapped = function () {
      var result = original.apply(this, arguments);
      if (typeof root.requestAnimationFrame === 'function') root.requestAnimationFrame(callback);
      else callback();
      return result;
    };
    wrapped.__vmestInsightRefreshWrapped = true;
    root[name] = wrapped;
    return true;
  }

  function refreshAll() {
    if (typeof document === 'undefined') return;
    wrapChart('lineChart', 'line');
    wrapChart('barChart', 'bar');
    wrapScatter();
    var canvases = document.querySelectorAll('canvas[id]');
    Array.prototype.forEach.call(canvases, function (canvas) {
      if (canvas.__vmestInsightSnapshot) renderCard(canvas, canvas.__vmestInsightSnapshot);
    });
    renderPieInsight();
    renderQualityInsight();
  }

  function queueRefresh() {
    if (refreshQueued) return;
    refreshQueued = true;
    var run = function () {
      refreshQueued = false;
      refreshAll();
    };
    if (typeof root.requestAnimationFrame === 'function') root.requestAnimationFrame(run);
    else setTimeout(run, 0);
  }

  function installHooks() {
    if (typeof document === 'undefined') return;
    wrapChart('lineChart', 'line');
    wrapChart('barChart', 'bar');
    wrapScatter();
    wrapRefresh('renderSectors', function () { renderPieInsight(); });
    wrapRefresh('renderCatalog', function () { renderQualityInsight(); });
  }

  function initialize() {
    if (typeof document === 'undefined') return;
    reduceMotion = !!(root.matchMedia && root.matchMedia('(prefers-reduced-motion: reduce)').matches);
    refreshAll();
    root.addEventListener('hashchange', queueRefresh);
    root.addEventListener('vmest:pagechange', queueRefresh);
  }

  root.VmestAutomatedInsightEngine = Object.freeze({
    analyzeChartData: analyzeChartData,
    analyzePie: analyzePie,
    analyzeQuality: analyzeQuality,
    correlationStrength: correlationStrength,
    iqrOutlier: iqrOutlier
  });

  if (typeof document !== 'undefined') {
    installHooks();
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initialize, { once: true });
    else initialize();
  }
})(window);
