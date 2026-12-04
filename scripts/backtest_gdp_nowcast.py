"""Backtest quarterly GDP-growth nowcasts using only published monthly inputs.

The target is quarterly GDP growth versus the same quarter a year earlier.
The 2010-price quarterly GDP levels provide the historical target through
2025-Q4; officially published NSO growth rates extend the target through the
latest released quarter. The separate 2020-price GDP level series is never
spliced into the 2010-price series.

Monthly indicators are aggregated as-of the publication date of the 1st, 2nd,
or 3rd usable monthly release in the quarter. A fold-specific median imputer
and standardizer feed a fixed Ridge regression. Seasonal Naive (last year's
same-quarter growth rate) is the benchmark. Existing forecast artifacts are
read only and are not rewritten.
"""
from __future__ import annotations

import csv
import json
import math
import statistics
from datetime import date, datetime, timezone
from pathlib import Path
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from data_paths import data_path

FEATURES = ("iip_yoy_pct", "cpi_yoy_pct", "retail_yoy_pct", "exports_yoy_pct", "imports_yoy_pct")
FEATURE_LABELS = {
    "iip_yoy_pct": "IIP so với cùng kỳ",
    "cpi_yoy_pct": "CPI so với cùng kỳ",
    "retail_yoy_pct": "Bán lẻ so với cùng kỳ",
    "exports_yoy_pct": "Xuất khẩu so với cùng kỳ",
    "imports_yoy_pct": "Nhập khẩu so với cùng kỳ",
}
MIN_FEATURES = 2
MIN_TRAINING_QUARTERS = 20
MIN_TEST_ORIGINS = 20
RIDGE_ALPHA = 10.0
OUTPUT_NAME = "gdp_quarterly_nowcast.json"


def read_rows(filename: str) -> list[dict[str, str]]:
    path = data_path(filename)
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def numeric(value: str | None) -> float | None:
    if value is None or value.strip() == "":
        return None
    try:
        parsed = float(value)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def quarter_parts(period: str) -> tuple[int, int]:
    year_text, quarter_text = period.split("-Q")
    return int(year_text), int(quarter_text)


def quarter_index(period: str) -> int:
    year, quarter = quarter_parts(period)
    return year * 4 + quarter


def previous_year_quarter(period: str) -> str:
    year, quarter = quarter_parts(period)
    return f"{year - 1:04d}-Q{quarter}"


def quarter_months(period: str) -> list[str]:
    year, quarter = quarter_parts(period)
    first_month = (quarter - 1) * 3 + 1
    return [f"{year:04d}-{month:02d}" for month in range(first_month, first_month + 3)]


def release_date(row: dict[str, str]) -> date | None:
    raw = row.get("published_on", "").strip()
    try:
        return date.fromisoformat(raw) if raw else None
    except ValueError:
        return None


def trade_yoy(current: dict[str, str], prior: dict[str, str] | None, field: str, as_of: date) -> float | None:
    if prior is None:
        return None
    current_date, prior_date = release_date(current), release_date(prior)
    if current_date is None or prior_date is None or current_date > as_of or prior_date > as_of:
        return None
    current_value, prior_value = numeric(current.get(field)), numeric(prior.get(field))
    if current_value is None or prior_value is None or current_value <= 0 or prior_value <= 0:
        return None
    return math.log(current_value / prior_value) * 100


def target_release_dates(monthly_rows: list[dict[str, str]]) -> dict[str, date]:
    """Use the quarter-ending NSO archive entry as the observable release date."""
    dates: dict[str, date] = {}
    by_month = {row["period"]: row for row in monthly_rows}
    for year in range(2010, datetime.now(timezone.utc).year + 1):
        for quarter in range(1, 5):
            period = f"{year:04d}-Q{quarter}"
            month = quarter * 3
            row = by_month.get(f"{year:04d}-{month:02d}")
            published = release_date(row) if row else None
            if published:
                dates[period] = published
    return dates


def gdp_targets(
    monthly_rows: list[dict[str, str]],
) -> tuple[dict[str, float], dict[str, str], dict[str, str], dict[str, date]]:
    """Build a consistent YoY-growth target, then append official 2026 releases."""
    levels_rows = read_rows("du_lieu_gdp_quy_muc_thuc_gia_2010.csv")
    levels = {row["thoi_gian"]: numeric(row.get("gdp_thuc_ty_vnd_gia_2010")) for row in levels_rows}
    levels = {period: value for period, value in levels.items() if value is not None and value > 0}

    targets: dict[str, float] = {}
    statuses: dict[str, str] = {}
    sources: dict[str, str] = {}
    for period, value in levels.items():
        prior = previous_year_quarter(period)
        if prior in levels:
            targets[period] = (value / levels[prior] - 1) * 100
            statuses[period] = "Tính từ chuỗi GDP thực quý giá so sánh 2010"
            sources[period] = "data/nso/processed/du_lieu_gdp_quy_muc_thuc_gia_2010.csv"

    for row in read_rows("du_lieu_tang_truong_gdp_quy.csv"):
        period = row.get("thoi_gian", "").strip()
        value = numeric(row.get("tang_truong_gdp_so_voi_cung_ky_pct"))
        if not period or value is None or quarter_index(period) <= quarter_index("2025-Q4"):
            continue
        targets[period] = value
        statuses[period] = row.get("trang_thai", "NSO")
        sources[period] = row.get("nguon", "https://www.nso.gov.vn/")

    monthly_by_url = {row.get("source_url", ""): release_date(row) for row in monthly_rows if row.get("source_url")}
    labels = target_release_dates(monthly_rows)
    for row in read_rows("du_lieu_tang_truong_gdp_quy.csv"):
        period = row.get("thoi_gian", "").strip()
        if period not in targets:
            continue
        published = monthly_by_url.get(row.get("nguon", ""))
        if published:
            labels[period] = published
        elif row.get("nguon"):
            # Some recent NSO releases are linked by the quarterly growth CSV
            # but omitted from the paginated monthly archive. Use the archive
            # month conservatively; this only controls whether the value is
            # available to a later training fold.
            import re
            match = re.search(r"/(20\d{2})/(\d{2})/", row["nguon"])
            if match:
                year, month = int(match.group(1)), int(match.group(2))
                labels[period] = date(year, month, 28)

    return targets, statuses, sources, labels


def release_cutoffs(period: str, monthly_by_period: dict[str, dict[str, str]]) -> list[tuple[int, date]]:
    """Return cutoffs after each usable in-quarter monthly source release."""
    available: list[tuple[int, date]] = []
    for month_index, month in enumerate(quarter_months(period), start=1):
        row = monthly_by_period.get(month)
        if not row or row.get("source_status") != "published_release":
            continue
        published = release_date(row)
        if published is None:
            continue
        has_any_feature = any(numeric(row.get(key)) is not None for key in ("iip_yoy_pct", "cpi_yoy_pct", "retail_yoy_pct"))
        has_any_feature = has_any_feature or any(numeric(row.get(key)) is not None for key in ("exports_usd", "imports_usd"))
        if has_any_feature:
            available.append((month_index, published))
    return available


def features_as_of(
    period: str,
    cutoff: date,
    monthly_by_period: dict[str, dict[str, str]],
) -> list[float | None]:
    observed: list[list[float | None]] = []
    for month in quarter_months(period):
        row = monthly_by_period.get(month)
        published = release_date(row) if row else None
        if not row or published is None or published > cutoff or row.get("source_status") != "published_release":
            continue
        prior_period = f"{int(month[:4]) - 1:04d}-{month[5:]}"
        prior = monthly_by_period.get(prior_period)
        observed.append([
            numeric(row.get("iip_yoy_pct")),
            numeric(row.get("cpi_yoy_pct")),
            numeric(row.get("retail_yoy_pct")),
            trade_yoy(row, prior, "exports_usd", cutoff),
            trade_yoy(row, prior, "imports_usd", cutoff),
        ])

    result: list[float | None] = []
    for column in range(len(FEATURES)):
        values = [row[column] for row in observed if row[column] is not None]
        result.append(statistics.fmean(values) if values else None)
    return result


def available_feature_count(vector: list[float | None]) -> int:
    return sum(value is not None for value in vector)


def solve_linear_system(matrix: list[list[float]], vector: list[float]) -> list[float]:
    """Solve a small dense system with partial pivoting (Ridge has p <= 5)."""
    size = len(vector)
    augmented = [row[:] + [vector[i]] for i, row in enumerate(matrix)]
    for column in range(size):
        pivot = max(range(column, size), key=lambda row: abs(augmented[row][column]))
        if abs(augmented[pivot][column]) < 1e-12:
            raise ArithmeticError("Ridge system is singular after regularization")
        if pivot != column:
            augmented[column], augmented[pivot] = augmented[pivot], augmented[column]
        pivot_value = augmented[column][column]
        augmented[column] = [value / pivot_value for value in augmented[column]]
        for row in range(size):
            if row == column:
                continue
            factor = augmented[row][column]
            if factor:
                augmented[row] = [
                    value - factor * pivot_component
                    for value, pivot_component in zip(augmented[row], augmented[column])
                ]
    return [augmented[i][-1] for i in range(size)]


def ridge_predict(
    train_x: list[list[float | None]], train_y: list[float], test_x: list[float | None]
) -> tuple[float, list[float | None]]:
    """Fixed-alpha Ridge with imputation/scaling fitted only on each train fold."""
    dimensions = [i for i in range(len(FEATURES)) if any(row[i] is not None for row in train_x)]
    medians = {
        i: statistics.median(row[i] for row in train_x if row[i] is not None)
        for i in dimensions
    }
    matrix = [[row[i] if row[i] is not None else medians[i] for i in dimensions] for row in train_x]
    test = [test_x[i] if test_x[i] is not None else medians[i] for i in dimensions]

    means = [statistics.fmean(row[j] for row in matrix) for j in range(len(dimensions))]
    scales = []
    for j, mean in enumerate(means):
        variance = statistics.fmean((row[j] - mean) ** 2 for row in matrix)
        scales.append(math.sqrt(variance) if variance > 1e-12 else 1.0)
    scaled = [[(row[j] - means[j]) / scales[j] for j in range(len(dimensions))] for row in matrix]
    scaled_test = [(test[j] - means[j]) / scales[j] for j in range(len(dimensions))]

    # Solve the small regularized least-squares system without external
    # dependencies; workflow source refresh runs before analysis packages install.
    width = len(dimensions)
    x_mean = [statistics.fmean(row[j] for row in scaled) for j in range(width)]
    y_mean = statistics.fmean(train_y)
    centered = [[row[j] - x_mean[j] for j in range(width)] for row in scaled]
    gram = [[
        sum(row[i] * row[j] for row in centered) + (RIDGE_ALPHA if i == j else 0.0)
        for j in range(width)
    ] for i in range(width)]
    rhs = [sum(centered[row][column] * (train_y[row] - y_mean) for row in range(len(train_y)))
           for column in range(width)]
    coefficients = solve_linear_system(gram, rhs)
    prediction = y_mean + sum((scaled_test[j] - x_mean[j]) * coefficients[j] for j in range(width))
    return prediction, [medians.get(i) for i in range(len(FEATURES))]


def metric_summary(actual: list[float], predicted: list[float]) -> dict[str, float | int | None]:
    if not actual:
        return {"n": 0, "mae_pp": None, "rmse_pp": None}
    errors = [prediction - truth for truth, prediction in zip(actual, predicted)]
    return {
        "n": len(errors),
        "mae_pp": statistics.fmean(abs(error) for error in errors),
        "rmse_pp": math.sqrt(statistics.fmean(error * error for error in errors)),
    }


def build_backtest(
    monthly_rows: list[dict[str, str]],
    targets: dict[str, float],
    target_dates: dict[str, date],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    monthly_by_period = {row["period"]: row for row in monthly_rows}
    all_periods = sorted(targets, key=quarter_index)
    tests: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    for info_months in (1, 2, 3):
        horizon_rows: list[dict[str, Any]] = []
        for period in all_periods:
            cutoffs = release_cutoffs(period, monthly_by_period)
            if len(cutoffs) < info_months:
                continue
            _, cutoff = cutoffs[info_months - 1]
            test_x = features_as_of(period, cutoff, monthly_by_period)
            if available_feature_count(test_x) < MIN_FEATURES:
                continue
            naive_period = previous_year_quarter(period)
            if naive_period not in targets or target_dates.get(naive_period, date.max) > cutoff:
                continue

            train_x: list[list[float | None]] = []
            train_y: list[float] = []
            for train_period in all_periods:
                if quarter_index(train_period) >= quarter_index(period):
                    break
                if target_dates.get(train_period, date.max) > cutoff:
                    continue
                train_cutoffs = release_cutoffs(train_period, monthly_by_period)
                if len(train_cutoffs) < info_months:
                    continue
                _, train_cutoff = train_cutoffs[info_months - 1]
                train_vector = features_as_of(train_period, train_cutoff, monthly_by_period)
                if available_feature_count(train_vector) < MIN_FEATURES:
                    continue
                train_x.append(train_vector)
                train_y.append(targets[train_period])
            if len(train_y) < MIN_TRAINING_QUARTERS:
                continue

            forecast, _ = ridge_predict(train_x, train_y, test_x)
            row = {
                "period": period,
                "information_months": info_months,
                "cutoff_date": cutoff.isoformat(),
                "actual_growth_yoy_pct": targets[period],
                "seasonal_naive_growth_yoy_pct": targets[naive_period],
                "ridge_nowcast_growth_yoy_pct": forecast,
                "feature_count": available_feature_count(test_x),
                "training_quarters": len(train_y),
                "target_status": "estimated_official" if "uoc_tinh" in period_status.get(period, "") else "historical_level_derived",
                "target_source": period_source.get(period, ""),
            }
            horizon_rows.append(row)
            tests.append(row)

        actual = [row["actual_growth_yoy_pct"] for row in horizon_rows]
        summaries.append({
            "information_months": info_months,
            "test_period_start": horizon_rows[0]["period"] if horizon_rows else None,
            "test_period_end": horizon_rows[-1]["period"] if horizon_rows else None,
            "model": "Ridge đa biến",
            "model_metrics": metric_summary(actual, [row["ridge_nowcast_growth_yoy_pct"] for row in horizon_rows]),
            "benchmark": "Seasonal Naive",
            "benchmark_metrics": metric_summary(actual, [row["seasonal_naive_growth_yoy_pct"] for row in horizon_rows]),
        })
    return tests, summaries


def latest_nowcast(
    monthly_rows: list[dict[str, str]],
    targets: dict[str, float],
    target_dates: dict[str, date],
) -> dict[str, Any] | None:
    monthly_by_period = {row["period"]: row for row in monthly_rows}
    latest_target = max(targets, key=quarter_index)
    target_year, target_quarter = quarter_parts(latest_target)
    target_period = f"{target_year + (1 if target_quarter == 4 else 0):04d}-Q{1 if target_quarter == 4 else target_quarter + 1}"
    cutoffs = release_cutoffs(target_period, monthly_by_period)
    if not cutoffs:
        return None
    info_months, cutoff = cutoffs[-1]
    test_x = features_as_of(target_period, cutoff, monthly_by_period)
    if available_feature_count(test_x) < MIN_FEATURES:
        return None

    all_periods = sorted(targets, key=quarter_index)
    train_x: list[list[float | None]] = []
    train_y: list[float] = []
    for period in all_periods:
        if quarter_index(period) >= quarter_index(target_period):
            break
        if target_dates.get(period, date.max) > cutoff:
            continue
        period_cutoffs = release_cutoffs(period, monthly_by_period)
        if len(period_cutoffs) < info_months:
            continue
        _, period_cutoff = period_cutoffs[info_months - 1]
        vector = features_as_of(period, period_cutoff, monthly_by_period)
        if available_feature_count(vector) < MIN_FEATURES:
            continue
        train_x.append(vector)
        train_y.append(targets[period])
    if len(train_y) < MIN_TRAINING_QUARTERS:
        return None

    prediction, medians = ridge_predict(train_x, train_y, test_x)
    naive_period = previous_year_quarter(target_period)
    return {
        "period": target_period,
        "as_of": cutoff.isoformat(),
        "information_months": info_months,
        "growth_yoy_pct": prediction,
        "seasonal_naive_growth_yoy_pct": targets.get(naive_period),
        "seasonal_naive_period": naive_period,
        "latest_observed_target_period": latest_target,
        "latest_observed_target_growth_yoy_pct": targets[latest_target],
        "latest_target_status": period_status.get(latest_target, ""),
        "features_available": [FEATURES[i] for i, value in enumerate(test_x) if value is not None],
        "feature_values": {FEATURES[i]: test_x[i] for i in range(len(FEATURES)) if test_x[i] is not None},
        "feature_labels": FEATURE_LABELS,
        "training_quarters": len(train_y),
        "model": "Ridge đa biến; alpha=10; chuẩn hóa và điền thiếu riêng trong từng cửa sổ huấn luyện",
        "target_unit": "% so với cùng kỳ năm trước",
        "target_status": "Ước tính của mô hình; không phải số liệu GDP chính thức",
        "target_source": "Kết hợp tăng trưởng tính từ GDP thực giá 2010 đến 2025-Q4 với mức tăng trưởng NSO công bố từ 2026-Q1",
    }


def main() -> None:
    global period_status, period_source
    monthly_rows = read_rows("nowcast_monthly_inputs.csv")
    targets, period_status, period_source, target_dates = gdp_targets(monthly_rows)
    tests, summaries = build_backtest(monthly_rows, targets, target_dates)
    latest = latest_nowcast(monthly_rows, targets, target_dates)

    depth1 = next((row for row in summaries if row["information_months"] == 1), None)
    depth2 = next((row for row in summaries if row["information_months"] == 2), None)
    def reliable(summary: dict[str, Any] | None) -> bool:
        return bool(summary and summary["model_metrics"]["n"] >= MIN_TEST_ORIGINS
                    and summary["model_metrics"]["rmse_pp"] is not None
                    and summary["benchmark_metrics"]["rmse_pp"] is not None
                    and summary["model_metrics"]["rmse_pp"] < summary["benchmark_metrics"]["rmse_pp"])

    payload = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "model": "Ridge đa biến",
        "benchmark": "Seasonal Naive",
        "target": "Tăng trưởng GDP thực quý so với cùng kỳ năm trước",
        "target_unit": "phần trăm; MAE/RMSE được báo cáo bằng điểm phần trăm",
        "inputs": "IIP, CPI, bán lẻ, xuất khẩu và nhập khẩu tháng; giá trị thiếu được điền bằng trung vị của cửa sổ huấn luyện",
        "backtest_method": "Mở rộng cửa sổ theo thời gian; tại mỗi quý chỉ dùng nhãn GDP đã công bố trước ngày chốt và dữ liệu tháng đã công bố đến thời điểm thông tin 1/2/3 tháng.",
        "release_vintage_caveat": "Ngày công bố lấy từ danh mục NSO. Trang lịch sử có thể được chỉnh sửa sau ngày đăng; đây là mô phỏng theo ngày công bố, không phải kho vintage GDP/macro hoàn chỉnh.",
        "thresholds": {"minimum_training_quarters": MIN_TRAINING_QUARTERS, "minimum_backtest_origins": MIN_TEST_ORIGINS, "minimum_observed_monthly_features": MIN_FEATURES, "ridge_alpha": RIDGE_ALPHA},
        "metrics_by_information_months": summaries,
        "backtest": tests,
        "latest_nowcast": latest,
        "integration_eligible": bool(latest and latest["information_months"] in (1, 2)
                                      and reliable(depth1) and reliable(depth2)),
        "eligible_information_months": [summary["information_months"] for summary in summaries if reliable(summary)],
        "data_coverage": json.loads(data_path("nowcast_monthly_inputs_manifest.json").read_text(encoding="utf-8")).get("coverage_by_variable", {}),
        "sources": {
            "monthly_nso_archive": "https://www.nso.gov.vn/bao-cao-tinh-hinh-kinh-te-xa-hoi-hang-thang/",
            "quarterly_nso_archive": "https://www.nso.gov.vn/tai-khoan-quoc-gia/thong-cao-bao-chi/",
            "historical_gdp": "data/nso/processed/du_lieu_gdp_quy_muc_thuc_gia_2010.csv",
            "latest_published_growth": "data/nso/processed/du_lieu_tang_truong_gdp_quy.csv",
        },
        "limitations": [
            "Historical macro web pages can contain revisions after first release; backtest release-date availability is approximate.",
            "Backtest origins are consecutive quarters, so their forecast errors may be serially dependent.",
            "GDP growth for 2010-2025 is calculated from the existing 2010-price quarterly level series; 2026 uses NSO-published year-over-year growth rates and does not splice GDP level series with different price bases.",
            "MAPE is omitted because the target is a growth rate that can approach or cross zero; MAE and RMSE are in percentage points.",
            "A historical backtest win does not establish a stable structural relationship or a causal effect.",
        ],
    }
    output = data_path(OUTPUT_NAME, for_write=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Nowcast backtest: {len(tests)} scored fold(s)")
    for row in summaries:
        print(json.dumps(row, ensure_ascii=True))
    print("Latest nowcast:", json.dumps(latest, ensure_ascii=True))
    print("Integration eligible:", payload["integration_eligible"])


if __name__ == "__main__":
    period_status: dict[str, str] = {}
    period_source: dict[str, str] = {}
    main()
