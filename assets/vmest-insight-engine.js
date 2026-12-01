/* Deterministic, presentation-only descriptions of the chart snapshots currently rendered. */
(function (root) {
  'use strict';

  var numberFormat = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 });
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
    return /%|điểm phần trăm|tăng trưởng|lạm phát|tỷ lệ|tỷ trọng|cơ cấu|đóng góp|lãi suất|share|growth|inflation/i.test(String(name || '') + ' ' + String(title || ''));
  }

  function measureUnit(name, title) {
    var text = String(name || '') + ' ' + String(title || '');
    if (/điểm\s*%|điểm phần trăm/i.test(text)) return 'điểm phần trăm';
    if (/\bMASE\b/i.test(text)) return 'điểm MASE';
    if (/\bCPI\b/i.test(text) && /(?:=\s*100|chỉ số|index)/i.test(text) && !/%|lạm phát|inflation|yoy/i.test(String(name || ''))) return 'điểm chỉ số';
    if (isRateSeries(name, title)) return '%';
    if (/nghìn\s*tỷ\s*vnd/i.test(text)) return 'nghìn tỷ VND';
    if (/nghìn\s*tỷ\s*usd/i.test(text)) return 'nghìn tỷ USD';
    if (/tỷ\s*usd/i.test(text)) return 'tỷ USD';
    if (/tỷ\s*vnd/i.test(text)) return 'tỷ VND';
    if (/triệu\s*usd/i.test(text)) return 'triệu USD';
    if (/triệu\s*vnd/i.test(text)) return 'triệu VND';
    if (/vnd\s*\/\s*usd/i.test(text)) return 'VND/USD';
    if (/usd\s*\/\s*vnd/i.test(text)) return 'USD/VND';
    if (/\biip\b|chỉ số|index/i.test(text)) return 'điểm chỉ số';
    return null;
  }

  function changeUnit(name, title) {
    var text = String(name || '') + ' ' + String(title || '');
    if (/%|MAPE|sMAPE|tăng trưởng|lạm phát|tỷ lệ|tỷ trọng|cơ cấu|đóng góp|lãi suất|share|growth|inflation/i.test(text)) return 'điểm phần trăm';
    if (/\bMASE\b/i.test(text)) return 'điểm MASE';
    return measureUnit(name, title);
  }

  function describeDelta(value, name, title) {
    var unit = changeUnit(name, title);
    return number(value) + (unit ? ' ' + unit : ' theo thang đo biểu đồ');
  }

  function describeMeasure(value, name, title) {
    var unit = measureUnit(name, title);
    return number(value) + (unit === '%' ? '%' : unit ? ' ' + unit : '');
  }

  function changeText(seriesName, title, first, last) {
    var delta = last.value - first.value;
    var direction = Math.abs(delta) < 1e-10 ? 'không đổi' : delta > 0 ? 'tăng' : 'giảm';
    var deltaText = describeDelta(Math.abs(delta), seriesName, title);
    var range = (first.label ? ' từ ' + first.label : '') + ' đến ' + (last.label || 'kỳ cuối');
    var name = String(seriesName || 'Chuỗi dữ liệu');
    if (direction === 'không đổi') return name + ' không đổi' + range + ', ở mức ' + describeMeasure(last.value, seriesName, title) + '.';
    return name + ' ' + direction + range + ', chênh ' + deltaText + '.';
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
    var years = points.map(function (p) { return finite(p.year) ? p.year : null; }).filter(finite);
    var period = years.length
      ? ', ' + Math.min.apply(null, years) + '–' + Math.max.apply(null, years)
      : '';
    var titleText = title ? String(title) + ': ' : '';
    if (!finite(r)) {
      return [titleText + points.length + ' cặp quan sát' + period + '; Pearson không xác định vì một biến không đổi.'];
    }
    var result = titleText + points.length + ' cặp quan sát: Pearson r = ' + number(r) + ', liên hệ ' + correlationStrength(r);
    if (finite(snapshot.spearman)) result += '; Spearman ρ = ' + number(snapshot.spearman);
    result += period + '.';
    return [result, 'Tương quan chỉ mô tả liên hệ trong mẫu, không kết luận quan hệ nhân quả.'];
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
    var metricName = String(series.name || title || '').replace(/\s*\(([^)]+)\)/g, ', $1');
    var isErrorMetric = /MAPE|sMAPE|MAE|RMSE|MASE|sai số/i.test(metricName + ' ' + String(title || ''));
    var unit = measureUnit(series.name, title);
    var sorted = rows.slice().sort(function (a, b) { return isErrorMetric ? a.value - b.value : b.value - a.value; });
    var best = sorted[0];
    var tied = sorted.filter(function (row) { return Math.abs(row.value - best.value) < 1e-10; });
    var prefix = isErrorMetric ? metricName + ' thấp nhất' : 'Cao nhất';
    var result = [prefix + ': ' + describeMeasure(best.value, series.name, title) + ' tại ' + tied.map(function (row) {
      return row.label;
    }).join(', ') + '.'];
    if (isErrorMetric && sorted.length > tied.length) {
      var next = sorted[tied.length];
      result.push('Kế tiếp: ' + next.label + ', ' + number(next.value) +
        (unit ? ' ' + unit : '') + '; chênh ' + describeDelta(Math.abs(next.value - best.value), series.name, title) + '.');
    } else if (!isErrorMetric) {
      var minValue = Math.min.apply(null, rows.map(function (row) { return row.value; }));
      var minRows = rows.filter(function (row) { return Math.abs(row.value - minValue) < 1e-10; });
      var maxValue = Math.max.apply(null, rows.map(function (row) { return row.value; }));
      result[0] = 'Cao nhất: ' + describeMeasure(maxValue, series.name, title) + ' tại ' + tied.map(function (row) { return row.label; }).join(', ') +
        '. Thấp nhất: ' + describeMeasure(minValue, series.name, title) + ' tại ' + minRows.map(function (row) { return row.label; }).join(', ') + '.';
      if (rows.some(function (row) { return row.value < 0; })) result.push('Có giá trị âm.');
      else if (rows.length > 1) result.push('Biên độ: ' + describeDelta(maxValue - minValue, series.name, title) + '.');
    }
    return result.slice(0, 2);
  }

  function analyzeLine(snapshot, title) {
    var labels = Array.isArray(snapshot.labels) ? snapshot.labels : [];
    var allSeries = Array.isArray(snapshot.series) ? snapshot.series : [];
    var series = allSeries.filter(function (item) {
      return !/cận dưới p80|cận trên p80/i.test(String(item && item.name || ''));
    });
    var lines = [];
    series.slice(0, 3).forEach(function (item) {
      var points = validPoints(item, labels);
      if (!points.length) return;
      if (points.length >= 2) lines.push(changeText(item.name, title, points[0], points[points.length - 1]));
      else lines.push(String(item.name || 'Chuỗi dữ liệu') + ': ' + describeMeasure(points[0].value, item.name, title) +
        (points[0].label ? ' tại ' + points[0].label : '') + '.');
    });

    var hasForecastBand = snapshot.band && Array.isArray(snapshot.band.lower) && Array.isArray(snapshot.band.upper);
    if (hasForecastBand && lines.length < 3) {
      var lower = snapshot.band.lower, upper = snapshot.band.upper, latest = null;
      for (var i = Math.min(lower.length, upper.length, labels.length) - 1; i >= 0; i -= 1) {
        if (finite(lower[i]) && finite(upper[i]) && upper[i] >= lower[i]) {
          latest = { label: chartLabel(labels[i]), width: upper[i] - lower[i] };
          break;
        }
      }
      if (latest) {
        var forecastSeries = series.length ? series[series.length - 1] : null;
        var forecastUnit = forecastSeries && measureUnit(forecastSeries.name, title);
        lines.push('Dải P80 tại ' + (latest.label || 'kỳ cuối') + ' rộng ' + number(latest.width) +
          (forecastUnit ? ' ' + forecastUnit : ' theo thang đo GDP') + '; độ rộng không thể hiện độ bao phủ thực tế.');
      }
    }
    return lines.slice(0, 3);
  }

  function analyzePie(items) {
    var valid = (Array.isArray(items) ? items : []).filter(function (item) {
      return item && typeof item.label === 'string' && finite(item.value) && item.value >= 0;
    });
    if (!valid.length) return [];
    var max = Math.max.apply(null, valid.map(function (item) { return item.value; }));
    var min = Math.min.apply(null, valid.map(function (item) { return item.value; }));
    var largest = valid.filter(function (item) { return Math.abs(item.value - max) < 1e-10; });
    var smallest = valid.filter(function (item) { return Math.abs(item.value - min) < 1e-10; });
    var describe = function (item) { return item.label + ' ' + number(item.value) + '%'; };
    var result = [
      'Tỷ trọng cao nhất: ' + largest.map(describe).join(', ') +
        (max !== min && smallest.length ? '; thấp nhất: ' + smallest.map(describe).join(', ') : '') + '.'
    ];
    var total = valid.reduce(function (sum, item) { return sum + item.value; }, 0);
    var topThree = valid.slice().sort(function (a, b) { return b.value - a.value; })
      .slice(0, 3).reduce(function (sum, item) { return sum + item.value; }, 0);
    if (valid.length >= 3 && total > 0) result.push('Ba nhóm lớn nhất chiếm ' + number(topThree) + '% tổng cơ cấu.');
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
    if (datasets.length) result.push('Danh mục có ' + datasets.length + ' mục dữ liệu' +
      (version ? ', phiên bản ' + String(version) : '') + '.');
    if (checks.length) result.push('Trong ' + checks.length + ' mục kiểm tra khóa, bản ghi trùng và số dòng, ' + passed +
      ' đạt và ' + (checks.length - passed) + ' cần xem lại; ' + duplicateCount +
      ' khóa trùng, ' + missingKeyCount + ' ô khóa thiếu, ' + missingCount +
      ' ô dữ liệu trống. Trạng thái đạt không đồng nghĩa mọi ô đều có giá trị; cần đối chiếu ghi chú của từng bộ dữ liệu.');
    return result;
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

  function directChild(parent, className) {
    if (!parent) return null;
    return Array.prototype.find.call(parent.children || [], function (child) {
      return child.classList && child.classList.contains(className);
    }) || null;
  }

  function ensurePageSummary(page) {
    if (!page) return null;
    var summary = directChild(page, 'vmest-page-summary');
    var header = directChild(page, 'section-head') || directChild(page, 'welcome');
    if (!summary && !header) {
      var heading = page.querySelector('h1,h2');
      header = heading && (heading.closest('.section-head') || heading.closest('.welcome') || heading);
    }
    if (!summary && header && header.parentNode) {
      summary = document.createElement('section');
      summary.className = 'vmest-page-summary';
      summary.setAttribute('aria-label', 'Tiêu đề và nhận định của trang');
      header.parentNode.insertBefore(summary, header);
      summary.appendChild(header);
    }
    if (!summary) return null;
    var existingCard = page.querySelector('.vmest-insight-card');
    if (existingCard && existingCard.parentNode !== summary) summary.appendChild(existingCard);
    return summary;
  }

  function makeQuickCard(summary) {
    if (!summary) return null;
    var existing = directChild(summary, 'vmest-insight-card');
    if (existing) return existing;
    var card = document.createElement('section');
    card.className = 'vmest-insight-card vmest-page-insight-card';
    card.setAttribute('aria-label', 'Nhận định tổng hợp');
    var header = document.createElement('div');
    header.className = 'vmest-insight-heading';
    var icon = document.createElement('span');
    icon.className = 'vmest-insight-icon';
    icon.textContent = '✦';
    icon.setAttribute('aria-hidden', 'true');
    var title = document.createElement('h3');
    title.className = 'vmest-insight-title';
    title.textContent = 'Nhận định nhanh';
    var content = document.createElement('div');
    content.className = 'vmest-insight-content';
    content.setAttribute('aria-live', 'polite');
    content.setAttribute('aria-busy', 'false');
    header.appendChild(icon);
    header.appendChild(title);
    card.appendChild(header);
    card.appendChild(content);
    summary.appendChild(card);
    return card;
  }

  function pageInsightContent(page, create) {
    var summary = ensurePageSummary(page);
    if (!summary) return null;
    var card = directChild(summary, 'vmest-insight-card');
    if (!card && create) card = makeQuickCard(summary);
    return card && card.querySelector('.vmest-insight-content');
  }

  function chartInsightList(page) {
    var summary = ensurePageSummary(page);
    if (!summary) return null;
    var list = directChild(summary, 'vmest-insight-chart-list');
    if (list) return list;
    list = document.createElement('div');
    list.className = 'vmest-insight-chart-list';
    list.setAttribute('aria-label', 'Nhận định biểu đồ và chỉ số');
    var card = directChild(summary, 'vmest-insight-card');
    if (card) card.insertAdjacentElement('afterend', list);
    else summary.appendChild(list);
    return list;
  }

  function addEmphasizedText(element, text) {
    var pattern = /[+-]?\\d+(?:[.,]\\d+)*(?:×IQR)?/g;
    var cursor = 0, match;
    while ((match = pattern.exec(text)) !== null) {
      if (match.index > cursor) element.appendChild(document.createTextNode(text.slice(cursor, match.index)));
      var strong = document.createElement('strong');
      strong.textContent = match[0];
      element.appendChild(strong);
      cursor = pattern.lastIndex;
    }
    if (cursor < text.length) element.appendChild(document.createTextNode(text.slice(cursor)));
  }

  function ensureInsightGroup(page, key, title) {
    var list = chartInsightList(page);
    if (!list) return null;
    var group = Array.prototype.find.call(list.children, function (item) {
      return item.getAttribute('data-vmest-insight-for') === key;
    });
    if (!group) {
      group = document.createElement('section');
      group.className = 'vmest-insight-chart-group';
      group.setAttribute('data-vmest-insight-for', key);
      var heading = document.createElement('h4');
      heading.className = 'vmest-insight-chart-title';
      group.appendChild(heading);
      var body = document.createElement('div');
      body.className = 'vmest-insight-chart-body';
      group.appendChild(body);
      list.appendChild(group);
    }
    group.querySelector('.vmest-insight-chart-title').textContent = title;
    return group.querySelector('.vmest-insight-chart-body');
  }

  function renderInsightGroup(page, key, title, statements, emptyText) {
    var body = ensureInsightGroup(page, key, title);
    if (!body) return;
    body.replaceChildren();
    if (!Array.isArray(statements) || !statements.length) {
      var empty = document.createElement('p');
      empty.className = 'vmest-insight-status';
      empty.textContent = emptyText || 'Chưa đủ dữ liệu hợp lệ để tạo nhận định cho mục này.';
      body.appendChild(empty);
      return;
    }
    var bullets = document.createElement('ul');
    statements.slice(0, 4).forEach(function (sentence, index) {
      var item = document.createElement('li');
      item.style.setProperty('--vmest-insight-delay', Math.min(index, 3) * 45 + 'ms');
      addEmphasizedText(item, String(sentence));
      bullets.appendChild(item);
    });
    body.appendChild(bullets);
  }

  function findInsightGroup(page, key) {
    if (!page) return null;
    return Array.prototype.find.call(page.querySelectorAll('.vmest-insight-chart-group'), function (item) {
      return item.getAttribute('data-vmest-insight-for') === key;
    }) || null;
  }

  function restoreInsightNote(node) {
    var parent = node && node.__vmestInsightOriginalParent;
    if (!parent || !node.parentNode) return;
    var next = node.__vmestInsightOriginalNext;
    if (next && next.parentNode === parent) parent.insertBefore(node, next);
    else parent.appendChild(node);
    delete node.__vmestInsightOriginalParent;
    delete node.__vmestInsightOriginalNext;
  }

  function removeInsightGroup(page, key, node) {
    var group = findInsightGroup(page, key);
    if (!group) return;
    if (node && group.contains(node)) restoreInsightNote(node);
    var list = group.parentNode;
    if (list) list.removeChild(group);
    if (list && list.classList && list.classList.contains('vmest-insight-chart-list') && !list.children.length && list.parentNode) {
      list.parentNode.removeChild(list);
    }
  }

  function renderExistingNote(page, selector, key, title) {
    if (!page) return;
    var node = page.querySelector(selector);
    if (!node || !(node.textContent || '').replace(/\s+/g, '').length) {
      removeInsightGroup(page, key, node);
      return;
    }
    pageInsightContent(page, true);
    var body = ensureInsightGroup(page, key, title);
    if (!body) return;
    if (node.parentNode !== body) {
      node.__vmestInsightOriginalParent = node.parentNode;
      node.__vmestInsightOriginalNext = node.nextSibling;
      body.replaceChildren(node);
    }
  }

  function renderCanvasInsight(canvas) {
    if (!canvas || !canvas.__vmestInsightSnapshot) return;
    if (canvas.dataset && canvas.dataset.vmestInsightManaged === 'true') return;
    var page = canvas.closest ? canvas.closest('.page') : null;
    if (!page) return;
    if (canvas.id === 'macro-scatter-chart' && page.querySelector('#scatter-summary')) return;
    pageInsightContent(page, true);
    var snapshot = canvas.__vmestInsightSnapshot;
    var panel = canvas.closest ? canvas.closest('.panel') : null;
    var panelTitle = panel && panel.querySelector ? panel.querySelector('.panel-title') : null;
    var chartTitle = snapshot.kind === 'scatter' && snapshot.title
      ? snapshot.title
      : (panelTitle ? panelTitle.textContent.trim() : snapshot.title || canvas.getAttribute('aria-label') || canvas.id);
    snapshot.panelTitle = panelTitle ? panelTitle.textContent.trim() : '';
    renderInsightGroup(page, 'chart:' + canvas.id, chartTitle, analyzeChartData(snapshot), 'Chưa đủ dữ liệu hợp lệ để tạo nhận định cho biểu đồ này.');
  }

  function renderPage(pageId) {
    if (typeof document === 'undefined') return;
    var page = typeof pageId === 'string' ? document.getElementById(pageId) : pageId;
    if (!page) return;
    ensurePageSummary(page);
    Array.prototype.forEach.call(page.querySelectorAll('canvas[id]'), renderCanvasInsight);
    var pieHost = page.querySelector('#sector-pie');
    if (pieHost) renderPieInsight(pieHost);
    var qualityHost = page.querySelector('#data-quality-summary');
    if (qualityHost) renderQualityInsight(qualityHost);
    renderExistingNote(page, '#scatter-summary', 'table:scatter-summary', 'Nhận định cặp biến đang chọn');
    renderExistingNote(page, '.model-callout', 'table:model-summary', 'Kết quả Training Lab và ghi chú');
  }

  function scheduleRender(canvas) {
    if (!canvas) return;
    var render = function () {
      var page = canvas.closest ? canvas.closest('.page') : null;
      if (page) renderPage(page);
      else renderCanvasInsight(canvas);
    };
    if (typeof root.requestAnimationFrame === 'function') root.requestAnimationFrame(render);
    else render();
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

  function parseVnNumber(text) {
    var clean = String(text || '').replace(/%/g, '').replace(/\\s/g, '');
    if (clean.indexOf(',') >= 0) clean = clean.replace(/\\./g, '').replace(',', '.');
    else clean = clean.replace(/,/g, '');
    var value = Number(clean);
    return Number.isFinite(value) ? value : null;
  }

  function renderPieInsight(host) {
    host = host || document.getElementById('sector-pie');
    if (!host) return;
    var page = host.closest ? host.closest('.page') : null;
    if (!page) return;
    var items = Array.prototype.map.call(host.querySelectorAll('.sector-pie-item'), function (row) {
      var label = row.querySelector('.sector-pie-label');
      var value = row.querySelector('.sector-pie-value');
      return { label: label ? label.textContent.trim() : '', value: value ? parseVnNumber(value.textContent) : null };
    });
    var panel = host.closest('.panel');
    var titleNode = panel && panel.querySelector('.panel-title');
    var title = titleNode ? titleNode.textContent.trim() : 'Cơ cấu GDP theo ngành';
    pageInsightContent(page, true);
    renderInsightGroup(page, 'chart:sector-pie', title, analyzeChartData({ kind: 'pie', items: items }), 'Chưa đủ dữ liệu hợp lệ để nhận định cơ cấu.');
  }

  function getData() {
    try { return D; } catch (error) { return null; }
  }

  function renderQualityInsight(host) {
    host = host || document.getElementById('data-quality-summary');
    if (!host) return;
    var page = host.closest ? host.closest('.page') : null;
    if (!page) return;
    var data = getData();
    var snapshot = {
      kind: 'quality',
      quality: data && data.quality,
      catalog: data && data.catalog,
      version: data && data.version && (data.version.id || data.version.label || '')
    };
    pageInsightContent(page, true);
    renderInsightGroup(page, 'table:data-quality', 'Chất lượng dữ liệu và danh mục', analyzeChartData(snapshot), 'Chưa có thông tin kiểm kê chất lượng trong phiên dữ liệu này.');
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
    ['overview','macro','macro-compare','growth-drivers','sector-agriculture','sector-industry','sector-services','trade','retail-fdi','regional','models','data-status'].forEach(function (id) {
      var page = document.getElementById(id);
      if (page) ensurePageSummary(page);
    });
    Array.prototype.forEach.call(document.querySelectorAll('canvas[id]'), function (canvas) {
      if (canvas.__vmestInsightSnapshot) renderCanvasInsight(canvas);
    });
    renderPieInsight();
    renderQualityInsight();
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
  }

  root.VmestAutomatedInsightEngine = Object.freeze({
    analyzeChartData: analyzeChartData,
    analyzePie: analyzePie,
    analyzeQuality: analyzeQuality,
    correlationStrength: correlationStrength,
    iqrOutlier: iqrOutlier,
    renderPage: renderPage
  });

  if (typeof document !== 'undefined') {
    installHooks();
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initialize, { once: true });
    else initialize();
  }
})(window);
