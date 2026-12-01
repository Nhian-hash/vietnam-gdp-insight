'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync(require('node:path').join(__dirname, '..', 'assets', 'vmest-insight-engine.js'), 'utf8');
const sandbox = { window: {} };
vm.runInNewContext(source, sandbox, { filename: 'vmest-insight-engine.js' });
const api = sandbox.window.VmestAutomatedInsightEngine;

function includes(statements, text) {
  assert.ok(statements.some((item) => item.includes(text)), 'Expected statements to include: ' + text + '\n' + statements.join('\n'));
}

const line = (values, labels, name) => api.analyzeChartData({
  kind: 'line',
  labels: labels || values.map((_, i) => String(2020 + i)),
  series: [{ name: name || 'GDP thực (tỷ USD)', values }]
});

includes(line([10, 12, 15]), 'tăng');
includes(line([15, 12, 10]), 'giảm');
includes(line([4, 4, 4]), 'không đổi');
assert.ok(!line([-2, 0, 3]).join(' ').includes('NaN'));
assert.ok(!line([-2, 0, 3]).join(' ').includes('Infinity'));
includes(line([1, null, 4, undefined, 8]), 'tăng');
includes(line([402.04, 437.71], ['2024', '2025'], 'GDP thực (tỷ USD cố định 2015)'), 'chênh 35,67 tỷ USD');
includes(line([6.14, 8.02], ['2024', '2025'], 'Tăng trưởng GDP thực (%)'), 'chênh 1,88 điểm phần trăm');
const unknownUnit = line([2, 5], ['A', 'B'], 'Giá trị chưa rõ').join(' ');
assert.ok(!unknownUnit.includes('chênh 3 đơn vị'), 'Unknown measures should not be assigned a fabricated generic unit.');

const tied = api.analyzeChartData({
  kind: 'bar',
  title: 'Đóng góp theo nhóm',
  labels: ['A', 'B', 'C'],
  series: [{ name: 'Đóng góp (điểm %)', values: [8, 8, -2] }]
});
includes(tied, 'A, B');

const metric = api.analyzeChartData({
  kind: 'bar',
  title: 'Training Lab',
  labels: ['GRU', 'Drift', 'LSTM'],
  series: [{ name: 'RMSE (tỷ USD)', values: [3.2, 1.1, 2.4] }]
});
includes(metric, 'Drift');
includes(metric, 'thấp nhất');
includes(metric, 'tỷ USD');
includes(metric, 'chênh 1,3 tỷ USD');
const mape = api.analyzeChartData({
  kind: 'bar', title: 'Training Lab', labels: ['Mô hình A', 'Mô hình B'],
  series: [{ name: 'MAPE (%)', values: [8.2, 10.1] }]
});
includes(mape, '8,2%');
includes(mape, '1,9 điểm phần trăm');

const scatter = api.analyzeChartData({
  kind: 'scatter',
  title: 'GDP và CPI',
  points: [{ year: 2020, x: 1, y: 2 }, { year: 2021, x: 2, y: 4 }, { year: 2022, x: 3, y: 6 }],
  pearson: 1,
  spearman: 1,
  n: 3
});
includes(scatter, '3 cặp quan sát');
includes(scatter, 'không kết luận quan hệ nhân quả');

const filteredBefore = line([1, 2, 3]);
const filteredAfter = line([1, 2, 6]);
assert.notDeepEqual(filteredBefore, filteredAfter);
includes(filteredAfter, 'chênh 5');

const quality = api.analyzeChartData({
  kind: 'quality',
  quality: [{ status: 'dat', duplicates: 0, missingKey: 0, missing: 2 }, { status: 'xem_lai', duplicates: 1, missingKey: 1, missing: 0 }],
  catalog: [{ file: 'a.csv' }, { file: 'b.csv' }],
  version: 'v1'
});
includes(quality, '2 mục dữ liệu');
includes(quality, '1 đạt và 1 cần xem lại');
includes(quality, '1 khóa trùng');
includes(quality, '2 ô dữ liệu trống');
includes(quality, 'không đồng nghĩa mọi ô đều có giá trị');

assert.deepEqual(Array.from(api.analyzeChartData({ kind: 'line', labels: [], series: [] })), []);
assert.equal(api.correlationStrength(0.1), 'rất yếu');
assert.equal(api.correlationStrength(-0.71), 'mạnh');


const hookedCanvas = { id: 'filtered-chart' };
const queued = [];
const hookDocument = {
  readyState: 'loading',
  addEventListener() {},
  getElementById(id) { return id === hookedCanvas.id ? hookedCanvas : null; }
};
const hookedWindow = {
  lineChart() { return 'rendered'; },
  barChart() { return 'rendered'; },
  scatterChart() { return 'rendered'; },
  requestAnimationFrame(callback) { queued.push(callback); },
  addEventListener() {}
};
const hookSandbox = { window: hookedWindow, document: hookDocument };
vm.runInNewContext(source, hookSandbox, { filename: 'vmest-insight-engine-hooks.js' });
hookedWindow.lineChart('filtered-chart', ['2024', '2025'], [{ name: 'GDP thực', values: [10, 12] }], {});
assert.deepEqual(Array.from(hookedCanvas.__vmestInsightSnapshot.series[0].values), [10, 12]);
hookedWindow.lineChart('filtered-chart', ['2024', '2025'], [{ name: 'GDP thực', values: [10, 18] }], {});
assert.deepEqual(Array.from(hookedCanvas.__vmestInsightSnapshot.series[0].values), [10, 18]);
hookedWindow.barChart('filtered-chart', ['GRU', 'Drift'], [4, 1], { series: 'RMSE' });
assert.equal(hookedCanvas.__vmestInsightSnapshot.kind, 'bar');
assert.deepEqual(Array.from(hookedCanvas.__vmestInsightSnapshot.series[0].values), [4, 1]);
assert.ok(queued.length >= 3, 'Chart redraws should schedule insight refreshes');

assert.ok(source.includes('vmest-page-summary'), 'Insights should share a page summary block.');
assert.ok(source.includes('renderExistingNote'), 'Existing table and model notes should join the shared block.');
assert.ok(!source.includes('vmest-chart-insight-card'), 'Per-chart insight cards should not be created.');
console.log('V-MEST automated insight tests passed.');
