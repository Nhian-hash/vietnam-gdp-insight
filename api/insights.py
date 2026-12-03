"""Pure deterministic rules for V-MEST dashboard insights."""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from .insight_config import HP_NEAR_TREND_THRESHOLD_PCT, OVERVIEW_REFERENCE_YEARS

SUPPORTED_INSIGHT_SECTIONS = frozenset({"overview", "gdp-real-structure", "macro", "growth-drivers", "trade", "agriculture", "industry", "services", "retail-fdi", "regional", "models", "hp-cycle"})

REAL_GDP_SOURCE = "World Bank WDI"
SECTOR_SOURCE = "NSO/GSO"

_SECTOR_SHARES = (
    ("ty_trong_nong_lam_thuy_san_pct", "nông, lâm, thủy sản"),
    ("ty_trong_cong_nghiep_xay_dung_pct", "công nghiệp và xây dựng"),
    ("ty_trong_dich_vu_pct", "dịch vụ"),
)
_REAL_GDP_SCALE = 1_000_000_000

_STATUS_LABELS = {
    "uoc_tinh": "ước tính",
    "so_bo": "sơ bộ",
    "chinh_thuc": "chính thức",
    "chinh_thuc_theo_bang_nguon": "chính thức theo bảng nguồn",
    "cong_bo_chinh_thuc_nso": "công bố chính thức NSO",
    "uoc_tinh_chinh_thuc": "ước tính chính thức",
    "uoc_tinh_luy_ke_chinh_thuc": "ước tính lũy kế chính thức",
    "uoc_tinh_chinh_thuc": "ước tính chính thức",
    "theo_bang_nguon": "theo bảng nguồn",
    "IMF_observed": "quan sát IMF",
}

_CPI_YOY_COLUMN = "cpi_thay_doi_cung_ky_pct"
_CPI_YTD_COLUMN = "cpi_binh_quan_luy_ke_yoy_pct"
_FX_COLUMN = "ty_gia_usd_vnd"
_IIP_COLUMN = "chi_so_iip_toan_nganh_2015_100"

_GDP_EXPENDITURE_COMPONENTS = (
    ("dong_gop_von_co_dinh_diem_pct", "vốn cố định"),
    ("dong_gop_ton_kho_diem_pct", "thay đổi tồn kho"),
    ("dong_gop_tieu_dung_nha_nuoc_diem_pct", "tiêu dùng nhà nước"),
    ("dong_gop_tieu_dung_ho_gia_dinh_diem_pct", "tiêu dùng hộ gia đình"),
    ("dong_gop_can_can_hang_hoa_dich_vu_diem_pct", "cán cân hàng hóa và dịch vụ"),
    ("dong_gop_chenh_lech_thong_ke_diem_pct", "chênh lệch thống kê"),
)

_SECTOR_SECTION_LABELS = {
    "agriculture": "Nông, lâm, thủy sản",
    "industry": "Công nghiệp và xây dựng",
    "services": "Dịch vụ",
}

_REGIONAL_PROVINCE_TYPE = "tinh_thanh_63_truyen_thong"
_REGIONAL_TYPE = "vung_thong_ke"
_REGIONAL_EXPECTED_PROVINCES = 63
_REGIONAL_EXPECTED_REGIONS = 6

_MODEL_LABELS = {
    "Drift_mean_log_change": "Drift",
    "Linear_log_trend": "xu hướng log tuyến tính",
    "Naive_last_value": "Naive",
    "GRU_logGDP": "GRU",
    "LSTM_logGDP": "LSTM",
    "SeasonalDrift": "Seasonal Drift",
    "ETS_DampedAdditive": "ETS xu hướng giảm tốc",
    "LogTrendQuarterDummies": "Log trend + biến giả quý",
    "SeasonalNaive": "Seasonal Naive",
}


def _number(value: Any) -> float | None:
    """Return a finite numeric value; blanks, booleans and invalid values are absent."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _year(value: Any) -> int | None:
    number = _number(value)
    if number is None or not number.is_integer():
        return None
    return int(number)


def _annual_rows(rows: Any, value_columns: tuple[str, ...]) -> dict[int, dict[str, Any]]:
    """Index valid annual rows and omit duplicate years to avoid double counting."""
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        return {}

    indexed: dict[int, dict[str, Any]] = {}
    duplicates: set[int] = set()
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        year = _year(row.get("nam"))
        if year is None or not any(_number(row.get(column)) is not None for column in value_columns):
            continue
        if year in indexed:
            duplicates.add(year)
        indexed[year] = dict(row)

    for duplicate_year in duplicates:
        indexed.pop(duplicate_year, None)
    return indexed


def _source(data: Mapping[str, Any], key: str, default: str) -> str:
    value = data.get(key)
    return str(value).strip() if value is not None and str(value).strip() else default


def _status_text(row: Mapping[str, Any]) -> str | None:
    value = row.get("trang_thai")
    if value is None or not str(value).strip():
        return None
    raw = str(value).strip()
    return _STATUS_LABELS.get(raw, raw.replace("_", " "))


def _status_clause(row: Mapping[str, Any], source: str) -> str:
    """Compact release status and provenance for insight text."""
    status = _status_text(row)
    return f"trạng thái {status}; nguồn {source}" if status else f"nguồn {source}"


def _status_pair_clause(
    current: Mapping[str, Any],
    baseline: Mapping[str, Any],
    current_year: int,
    baseline_year: int,
    source: str,
) -> str:
    current_status = _status_text(current)
    baseline_status = _status_text(baseline)
    if current_status and baseline_status and current_status != baseline_status:
        return f"trạng thái năm {baseline_year} {baseline_status}, năm {current_year} {current_status}; nguồn {source}"
    status = current_status or baseline_status
    return f"trạng thái {status}; nguồn {source}" if status else f"nguồn {source}"




def format_vi(value: float, digits: int = 2) -> str:
    """Format a finite number with Vietnamese decimal and thousands separators."""
    rounded = round(value, digits)
    if rounded == 0:
        rounded = 0.0
    formatted = f"{abs(rounded):,.{digits}f}"
    integer, fraction = formatted.split(".")
    integer = integer.replace(",", ".")
    sign = "-" if rounded < 0 else ""
    return f"{sign}{integer},{fraction}"


def _format_signed_vi(value: float, digits: int = 2) -> str:
    formatted = format_vi(value, digits)
    return f"+{formatted}" if value > 0 else formatted


def _overview(data: Mapping[str, Any]) -> list[str]:
    growth_by_year = _annual_rows(
        data.get("growth_rows"),
        ("tang_truong_gdp_thuc_pct",),
    )
    if not growth_by_year:
        return []

    source = _source(data, "source", REAL_GDP_SOURCE)
    latest_year = max(growth_by_year)
    latest = growth_by_year[latest_year]
    latest_growth = _number(latest.get("tang_truong_gdp_thuc_pct"))
    if latest_growth is None:
        return []

    qualifier = _status_clause(latest, source)
    statements = [
        f"Tăng trưởng GDP thực năm {latest_year} đạt {format_vi(latest_growth)}% — {qualifier}."
    ]

    has_overview_detail = any(
        isinstance(data.get(key), Sequence) and not isinstance(data.get(key), (str, bytes))
        for key in ("quarter_rows", "cpi_rows", "sector_rows", "forecast_rows")
    )

    reference_years = range(latest_year - OVERVIEW_REFERENCE_YEARS, latest_year)
    if all(year in growth_by_year for year in reference_years):
        reference_values = [
            _number(growth_by_year[year].get("tang_truong_gdp_thuc_pct"))
            for year in reference_years
        ]
        if all(value is not None for value in reference_values):
            average = sum(value for value in reference_values if value is not None) / OVERVIEW_REFERENCE_YEARS
            difference = latest_growth - average
            statements[0] = (
                f"Tăng trưởng GDP thực năm {latest_year} đạt {format_vi(latest_growth)}%; "
                f"bình quân giai đoạn {latest_year - OVERVIEW_REFERENCE_YEARS}–{latest_year - 1} "
                f"là {format_vi(average)}%, chênh lệch {_format_signed_vi(difference)} "
                f"điểm phần trăm — {qualifier}."
            )

    if len(growth_by_year) >= 2:
        rank = 1
        for year, row in growth_by_year.items():
            if year == latest_year:
                continue
            other_growth = _number(row.get("tang_truong_gdp_thuc_pct"))
            if other_growth is not None and other_growth > latest_growth:
                rank += 1
        first_year = min(growth_by_year)
        last_year = max(growth_by_year)
        count = len(growth_by_year)
        rank_statement = (
            f"Năm {latest_year} xếp thứ {rank}/{count} trong chuỗi {first_year}–{last_year}, "
            f"tính từ mức tăng cao nhất — {qualifier}."
        )
        if has_overview_detail:
            rank_clause = (
                f"năm {latest_year} xếp thứ {rank}/{count} trong chuỗi {first_year}–{last_year}, "
                "tính từ mức tăng cao nhất"
            )
            statements[0] = statements[0].rstrip(".") + "; " + rank_clause + "."
        else:
            statements.append(rank_statement)

    quarter_statement: str | None = None
    quarter_rows = data.get("quarter_rows")
    if isinstance(quarter_rows, Sequence) and not isinstance(quarter_rows, (str, bytes)):
        def quarter_label(period: str) -> str:
            year, _, quarter = period.partition("-Q")
            roman = {"1": "I", "2": "II", "3": "III", "4": "IV"}.get(quarter, quarter)
            return f"quý {roman}/{year}" if year and quarter else period

        valid_quarters: dict[str, dict[str, Any]] = {}
        for row in quarter_rows:
            if not isinstance(row, Mapping):
                continue
            period = str(row.get("thoi_gian") or row.get("period") or "").strip()
            value = _number(row.get("tang_truong_gdp_so_voi_cung_ky_pct", row.get("growth")))
            if period and value is not None:
                valid_quarters[period] = dict(row)
        ordered_quarters = [valid_quarters[key] for key in sorted(valid_quarters)]
        if ordered_quarters:
            latest_quarter = ordered_quarters[-1]
            latest_period = str(latest_quarter.get("thoi_gian") or latest_quarter.get("period"))
            latest_quarter_value = _number(
                latest_quarter.get("tang_truong_gdp_so_voi_cung_ky_pct", latest_quarter.get("growth"))
            )
            latest_quarter_year = latest_period[:4]
            same_year = [
                row for row in ordered_quarters
                if str(row.get("thoi_gian") or row.get("period") or "").startswith(latest_quarter_year)
            ]
            first_quarter = same_year[0] if same_year else None
            first_quarter_value = _number(
                first_quarter.get("tang_truong_gdp_so_voi_cung_ky_pct", first_quarter.get("growth"))
            ) if first_quarter else None
            latest_label = quarter_label(latest_period)
            quarter_source = _source(data, "quarter_source", "NSO")
            quarter_clause = _status_clause(latest_quarter, quarter_source)
            if latest_quarter_value is not None:
                sentence = (
                    f"Tăng trưởng GDP so với cùng kỳ tại {latest_label} đạt "
                    f"{format_vi(latest_quarter_value)}%"
                )
                if first_quarter is not None and first_quarter is not latest_quarter and first_quarter_value is not None:
                    first_period = str(first_quarter.get("thoi_gian") or first_quarter.get("period"))
                    first_label = quarter_label(first_period)
                    difference = latest_quarter_value - first_quarter_value
                    relation = "cao hơn" if difference > 0 else "thấp hơn" if difference < 0 else "bằng"
                    sentence += (
                        f", {relation} {format_vi(abs(difference))} điểm phần trăm "
                        f"so với {first_label}"
                    )
                quarter_statement = f"{sentence}; {quarter_clause}."

    cpi_statement: str | None = None
    cpi_rows = data.get("cpi_rows")
    if isinstance(cpi_rows, Sequence) and not isinstance(cpi_rows, (str, bytes)):
        valid_cpi = [
            dict(row) for row in cpi_rows
            if isinstance(row, Mapping)
            and _number(row.get(_CPI_YTD_COLUMN)) is not None
            and str(row.get("thoi_gian") or "").strip()
        ]
        if valid_cpi:
            latest_cpi = max(valid_cpi, key=lambda row: str(row.get("thoi_gian") or ""))
            cpi_value = _number(latest_cpi.get(_CPI_YTD_COLUMN))
            cpi_year = _year(latest_cpi.get("nam"))
            cpi_month = _year(latest_cpi.get("thang"))
            if cpi_year is None or cpi_month is None:
                period = str(latest_cpi.get("thoi_gian") or "")
                try:
                    cpi_year, cpi_month = int(period[:4]), int(period[5:7])
                except (TypeError, ValueError):
                    cpi_year = cpi_month = None
            if cpi_value is not None and cpi_year is not None and cpi_month is not None:
                cpi_statement = (
                    f"CPI bình quân lũy kế {cpi_month} tháng năm {cpi_year} là {format_vi(cpi_value)}%; "
                    f"{_status_clause(latest_cpi, _source(data, 'cpi_source', 'NSO'))}."
                )

    sector_statement: str | None = None
    sector_by_year = _annual_rows(
        data.get("sector_rows"),
        tuple(column for column, _ in _SECTOR_SHARES),
    )
    if sector_by_year:
        sector_year = max(sector_by_year)
        sector_row = sector_by_year[sector_year]
        shares = [
            (column, label, _number(sector_row.get(column)))
            for column, label in _SECTOR_SHARES
            if _number(sector_row.get(column)) is not None
        ]
        if shares:
            highest = max(shares, key=lambda item: item[2])
            lowest = min(shares, key=lambda item: item[2])
            sector_source = _source(data, "sector_source", SECTOR_SOURCE)
            baseline_year = sector_year - 5
            baseline = sector_by_year.get(baseline_year)
            baseline_share = _number(baseline.get(highest[0])) if baseline else None
            sentence = (
                f"Cơ cấu GDP giá hiện hành năm {sector_year}: khu vực {highest[1]} cao nhất "
                f"({format_vi(highest[2])}%), còn {lowest[1]} thấp nhất ({format_vi(lowest[2])}%)"
            )
            if baseline is not None and baseline_share is not None:
                sentence += (
                    f"; tỷ trọng {highest[1]} chênh {_format_signed_vi(highest[2] - baseline_share)} "
                    f"điểm phần trăm so với năm {baseline_year}"
                )
                release = _status_pair_clause(
                    sector_row, baseline, sector_year, baseline_year, sector_source
                )
            else:
                release = _status_clause(sector_row, sector_source)
            sector_statement = f"{sentence}; {release}."

    forecast_statement: str | None = None
    forecast_rows = data.get("forecast_rows")
    if isinstance(forecast_rows, Sequence) and not isinstance(forecast_rows, (str, bytes)):
        valid_forecasts = [
            dict(row) for row in forecast_rows
            if isinstance(row, Mapping)
            and _number(row.get("gdp_thuc_du_bao_usd_2015")) is not None
            and _year(row.get("nam_du_bao")) is not None
        ]
        if valid_forecasts:
            last_forecast_year = max(_year(row.get("nam_du_bao")) for row in valid_forecasts)
            final_rows = [
                row for row in valid_forecasts
                if _year(row.get("nam_du_bao")) == last_forecast_year
            ]
            values_b = [
                value / _REAL_GDP_SCALE
                for row in final_rows
                if (value := _number(row.get("gdp_thuc_du_bao_usd_2015"))) is not None
            ]
            model_count = len({str(row.get("mo_hinh") or "") for row in final_rows if row.get("mo_hinh")}) or len(values_b)
            if values_b:
                if len(values_b) > 1:
                    forecast_statement = (
                        f"Theo chuỗi GDP thực World Bank WDI, đến năm {last_forecast_year}, "
                        f"{model_count} mô hình hiện có cho mức GDP dự báo "
                        f"trong khoảng {format_vi(min(values_b))}–{format_vi(max(values_b))} tỷ USD "
                        "theo giá cố định năm 2015; đây là khoảng giữa các mô hình, không phải khoảng xác suất."
                    )
                else:
                    model = str(final_rows[0].get("mo_hinh") or "mô hình hiện có")
                    forecast_statement = (
                        f"Mức GDP thực dự báo năm {last_forecast_year} của {model} là "
                        f"{format_vi(values_b[0])} tỷ USD theo giá cố định năm 2015; "
                        "đây là kết quả mô hình, không phải số liệu chính thức."
                    )

    details: list[str] = []
    if quarter_statement and cpi_statement:
        details.append(f"{quarter_statement} {cpi_statement}")
    elif quarter_statement:
        details.append(quarter_statement)
    elif cpi_statement:
        details.append(cpi_statement)
    if sector_statement:
        details.append(sector_statement)
    if forecast_statement:
        details.append(forecast_statement)

    return (statements + details)[:4] if has_overview_detail else statements

def _gdp_real_structure(data: Mapping[str, Any]) -> list[str]:
    real_by_year = _annual_rows(
        data.get("real_rows"),
        ("gdp_thuc_usd_2015",),
    )
    sector_columns = tuple(column for column, _ in _SECTOR_SHARES)
    sector_by_year = _annual_rows(data.get("sector_rows"), sector_columns)
    statements: list[str] = []

    real_source = _source(data, "real_source", REAL_GDP_SOURCE)
    if real_by_year:
        latest_real_year = max(real_by_year)
        real_row = real_by_year[latest_real_year]
        real_value = _number(real_row.get("gdp_thuc_usd_2015"))
        if real_value is not None:
            statements.append(
                f"GDP thực năm {latest_real_year} đạt "
                f"{format_vi(real_value / _REAL_GDP_SCALE)} tỷ USD theo giá cố định năm 2015 "
                f"— {_status_clause(real_row, real_source)}."
            )

    if not sector_by_year:
        return statements

    sector_source = _source(data, "sector_source", SECTOR_SOURCE)
    latest_sector_year = max(sector_by_year)
    latest_sector_row = sector_by_year[latest_sector_year]
    available_shares = [
        (column, label, _number(latest_sector_row.get(column)))
        for column, label in _SECTOR_SHARES
        if _number(latest_sector_row.get(column)) is not None
    ]
    if not available_shares:
        return statements

    top_column, top_label, top_share = max(
        available_shares,
        key=lambda item: item[2] if item[2] is not None else -math.inf,
    )
    baseline_year = latest_sector_year - 5
    baseline_row = sector_by_year.get(baseline_year)
    baseline_share = _number(baseline_row.get(top_column)) if baseline_row else None

    if baseline_row is not None and baseline_share is not None and top_share is not None:
        difference = top_share - baseline_share
        status = _status_pair_clause(
            latest_sector_row,
            baseline_row,
            latest_sector_year,
            baseline_year,
            sector_source,
        )
        statements.append(
            f"Cơ cấu GDP giá hiện hành năm {latest_sector_year} có tỷ trọng cao nhất "
            f"ở khu vực {top_label} với {format_vi(top_share)}%; chênh lệch so với "
            f"năm {baseline_year} là {_format_signed_vi(difference)} điểm phần trăm — {status}."
        )
    elif top_share is not None:
        status = _status_clause(latest_sector_row, sector_source)
        statements.append(
            f"Cơ cấu GDP giá hiện hành năm {latest_sector_year} có tỷ trọng cao nhất "
            f"ở khu vực {top_label} với {format_vi(top_share)}% — {status}."
        )

    return statements

def _month_key(value: Any) -> tuple[int, int] | None:
    """Parse an ISO-like monthly period without assuming a particular day."""
    if value is None:
        return None
    parts = str(value).strip().split("-")
    if len(parts) < 2:
        return None
    try:
        year, month = int(parts[0]), int(parts[1])
    except (TypeError, ValueError):
        return None
    return (year, month) if year > 0 and 1 <= month <= 12 else None


def _monthly_rows(rows: Any, value_columns: tuple[str, ...]) -> dict[tuple[int, int], dict[str, Any]]:
    """Index monthly rows and drop duplicate periods rather than choosing arbitrarily."""
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        return {}
    indexed: dict[tuple[int, int], dict[str, Any]] = {}
    duplicates: set[tuple[int, int]] = set()
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        period = _month_key(row.get("thoi_gian"))
        if period is None or not any(_number(row.get(column)) is not None for column in value_columns):
            continue
        if period in indexed:
            duplicates.add(period)
        indexed[period] = dict(row)
    for duplicate_period in duplicates:
        indexed.pop(duplicate_period, None)
    return indexed


def _month_label(period: tuple[int, int]) -> str:
    year, month = period
    return f"{month:02d}/{year}"


def _date_label(value: Any) -> str | None:
    period = _month_key(value)
    if period is None:
        return None
    parts = str(value).strip().split("-")
    if len(parts) < 3:
        return f"{period[1]:02d}/{period[0]}"
    try:
        day = int(parts[2][:2])
    except (TypeError, ValueError):
        return f"{period[1]:02d}/{period[0]}"
    return f"{day:02d}/{period[1]:02d}/{period[0]}"


def _macro(data: Mapping[str, Any]) -> list[str]:
    statements: list[str] = []
    cpi_source = _source(data, "cpi_source", "NSO")
    cpi_by_month = _monthly_rows(
        data.get("cpi_rows"),
        (_CPI_YOY_COLUMN, _CPI_YTD_COLUMN),
    )
    if cpi_by_month:
        latest_period = max(cpi_by_month)
        latest = cpi_by_month[latest_period]
        month_label = _month_label(latest_period)
        ytd_value = _number(latest.get(_CPI_YTD_COLUMN))
        yoy_value = _number(latest.get(_CPI_YOY_COLUMN))
        cpi_status = _status_clause(latest, cpi_source)
        measures: list[str] = []
        if ytd_value is not None:
            measures.append(f"bình quân lũy kế {format_vi(ytd_value)}%")
        if yoy_value is not None:
            measures.append(f"riêng tháng {format_vi(yoy_value)}%")
        if measures:
            statements.append(
                f"CPI đến {month_label}: {', '.join(measures)} so với cùng kỳ — {cpi_status}."
            )

        comparable = [
            (period, row, _number(row.get(_CPI_YOY_COLUMN)))
            for period, row in cpi_by_month.items()
            if _number(row.get(_CPI_YOY_COLUMN)) is not None
        ]
        if len(comparable) >= 2:
            peak_period, peak_row, peak_value = max(comparable, key=lambda item: item[2])
            first_period = min(period for period, _, _ in comparable)
            last_period = max(period for period, _, _ in comparable)
            # The peak adds no information when it is the latest month already reported above.
            if peak_period != latest_period:
                statements.append(
                    f"CPI cùng kỳ cao nhất từ {_month_label(first_period)} đến "
                    f"{_month_label(last_period)} là {format_vi(peak_value)}% "
                    f"vào {_month_label(peak_period)} — {_status_clause(peak_row, cpi_source)}."
                )

    fx_source = _source(data, "fx_source", "IMF IFS")
    fx_by_month = _monthly_rows(data.get("fx_rows"), (_FX_COLUMN,))
    if fx_by_month:
        latest_period = max(fx_by_month)
        latest = fx_by_month[latest_period]
        latest_value = _number(latest.get(_FX_COLUMN))
        if latest_value is not None:
            comparison = ""
            previous_year, previous_month = latest_period
            previous_period = (
                (previous_year - 1, 12) if previous_month == 1
                else (previous_year, previous_month - 1)
            )
            previous = fx_by_month.get(previous_period)
            previous_value = _number(previous.get(_FX_COLUMN)) if previous else None
            if previous_value is not None:
                difference = latest_value - previous_value
                percent = difference / previous_value * 100 if previous_value != 0 else None
                comparison = f", chênh {_format_signed_vi(difference)} VND/USD"
                if percent is not None:
                    comparison += f", tương ứng {_format_signed_vi(percent)}%"
                comparison += f" so với {_month_label(previous_period)}"
            rate_type = str(latest.get("loai_ty_gia") or "").strip()
            rate_label = "Tỷ giá bình quân kỳ" if rate_type == "binh_quan_ky" else "Tỷ giá"
            statements.append(
                f"{rate_label} đạt "
                f"{format_vi(latest_value)} VND/USD tháng {_month_label(latest_period)}{comparison} — "
                f"{_status_clause(latest, fx_source)}."
            )
    return statements

def _growth_drivers(data: Mapping[str, Any]) -> list[str]:
    rows = _annual_rows(
        data.get("contribution_rows"),
        ("tang_truong_gdp_thuc_chi_tieu_pct",)
        + tuple(column for column, _ in _GDP_EXPENDITURE_COMPONENTS),
    )
    if not rows:
        return []
    source = _source(data, "source", "NSO")
    latest_year = max(rows)
    latest = rows[latest_year]
    growth = _number(latest.get("tang_truong_gdp_thuc_chi_tieu_pct"))

    components = [
        (column, label, _number(latest.get(column)))
        for column, label in _GDP_EXPENDITURE_COMPONENTS
        if _number(latest.get(column)) is not None
    ]
    positive = [item for item in components if item[2] > 0]
    negative = [item for item in components if item[2] < 0]
    details: list[str] = []
    if positive:
        _, label, value = max(positive, key=lambda item: item[2])
        details.append(f"đóng góp dương lớn nhất: {label}, {_format_signed_vi(value)} điểm phần trăm")
    if negative:
        _, label, value = min(negative, key=lambda item: item[2])
        details.append(f"đóng góp âm lớn nhất: {label}, {format_vi(value)} điểm phần trăm")

    if growth is None and not details:
        return []
    lead = f"Năm {latest_year}"
    if growth is not None:
        lead += f", GDP thực theo phương pháp chi tiêu tăng {format_vi(growth)}%"
    if details:
        lead += ("; " if growth is not None else ", ") + "; ".join(details)
    return [f"{lead} — {_status_clause(latest, source)}."]

def _trade(data: Mapping[str, Any]) -> list[str]:
    statements: list[str] = []
    trade_source = _source(data, "trade_source", "NSO")
    trade_columns = (
        "kim_ngach_xuat_khau_usd",
        "kim_ngach_nhap_khau_usd",
        "can_can_thuong_mai_usd",
    )
    trade_by_month = _monthly_rows(data.get("trade_rows"), trade_columns)
    if trade_by_month:
        period = max(trade_by_month)
        row = trade_by_month[period]
        parts: list[str] = []
        export_value = _number(row.get("kim_ngach_xuat_khau_usd"))
        import_value = _number(row.get("kim_ngach_nhap_khau_usd"))
        balance_value = _number(row.get("can_can_thuong_mai_usd"))
        if export_value is not None:
            parts.append(f"xuất khẩu {format_vi(export_value / 1_000_000_000)} tỷ USD")
        if import_value is not None:
            parts.append(f"nhập khẩu {format_vi(import_value / 1_000_000_000)} tỷ USD")
        if balance_value is not None:
            balance_label = "thặng dư" if balance_value > 0 else "thâm hụt" if balance_value < 0 else "cân bằng"
            parts.append(f"{balance_label} thương mại {format_vi(abs(balance_value) / 1_000_000_000)} tỷ USD")
        if parts:
            statements.append(
                f"Tháng {_month_label(period)}, {', '.join(parts)} — "
                f"{_status_clause(row, trade_source)}."
            )

    iip_source = _source(data, "iip_source", "NSO")
    iip_by_month = _monthly_rows(
        data.get("iip_rows"),
        (
            _IIP_COLUMN,
            "tang_truong_mom_pct",
            "tang_truong_yoy_pct",
            "tang_truong_luy_ke_yoy_pct",
        ),
    )
    if iip_by_month:
        period = max(iip_by_month)
        row = iip_by_month[period]
        index_value = _number(row.get(_IIP_COLUMN))
        details: list[str] = []
        mom_value = _number(row.get("tang_truong_mom_pct"))
        yoy_value = _number(row.get("tang_truong_yoy_pct"))
        ytd_value = _number(row.get("tang_truong_luy_ke_yoy_pct"))
        def growth_detail(value: float, period_label: str) -> str:
            if value > 0:
                return f"tăng {format_vi(value)}% {period_label}"
            if value < 0:
                return f"giảm {format_vi(abs(value))}% {period_label}"
            return f"không đổi {period_label}"

        if mom_value is not None:
            details.append(growth_detail(mom_value, "so với tháng trước"))
        if yoy_value is not None:
            details.append(growth_detail(yoy_value, "so với cùng kỳ"))
        if ytd_value is not None:
            details.append(f"lũy kế từ đầu năm {format_vi(ytd_value)}% so với cùng kỳ")
        comparison = f"; {', '.join(details)}" if details else ""
        if index_value is not None:
            statements.append(
                f"IIP tháng {_month_label(period)} đạt {format_vi(index_value)} điểm, năm gốc 2015=100"
                f"{comparison} — {_status_clause(row, iip_source)}."
            )
        elif details:
            statements.append(
                f"IIP tháng {_month_label(period)}: {', '.join(details)}"
                f" — {_status_clause(row, iip_source)}."
            )
    return statements

def _sector_year(row: Mapping[str, Any]) -> int | None:
    """Read the year prefix used by the NSO quarterly and year-to-date data."""
    period = str(row.get("ky") or "").strip()
    try:
        return int(period[:4])
    except (TypeError, ValueError):
        return None


def _sector_period_order(row: Mapping[str, Any]) -> tuple[int, int]:
    """Sort a sector period by year and quarter/YTD order for deterministic selection."""
    period = str(row.get("ky") or "").strip().upper()
    year = _sector_year(row) or 0
    if "9M" in period:
        return year, 9
    if "Q" in period:
        try:
            return year, int(period.rsplit("Q", 1)[1])
        except (TypeError, ValueError):
            pass
    return year, 0


def _sector_insights(section_id: str, data: Mapping[str, Any]) -> list[str]:
    """Summarize current sector growth, contribution and leading subsector."""
    area_label = _SECTOR_SECTION_LABELS.get(section_id)
    rows = data.get("sector_rows")
    if area_label is None or not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        return []

    sector_rows = [
        dict(row)
        for row in rows
        if isinstance(row, Mapping) and row.get("khu_vuc_ma") == section_id
    ]
    if not sector_rows:
        return []

    source = _source(data, "source", SECTOR_SOURCE)
    statements: list[str] = []
    ytd_rows = [
        row for row in sector_rows
        if row.get("cap_phan_tich") == "9m_broad"
        and _sector_year(row) is not None
        and _number(row.get("tang_truong_gdp_thuc_yoy_pct")) is not None
    ]
    latest_ytd = max(ytd_rows, key=_sector_period_order) if ytd_rows else None

    if latest_ytd is not None:
        period_label = str(latest_ytd.get("ky_hien_thi") or latest_ytd.get("ky") or "").strip()
        growth = _number(latest_ytd.get("tang_truong_gdp_thuc_yoy_pct"))
        gdp_share = _number(latest_ytd.get("ty_trong_gdp_9_thang_pct"))
        contribution_share = _number(latest_ytd.get("ty_trong_dong_gop_tang_truong_pct"))
        details: list[str] = []
        if gdp_share is not None:
            details.append(f"tỷ trọng GDP là {format_vi(gdp_share)}%")
        if contribution_share is not None:
            details.append(f"đóng góp {format_vi(contribution_share)}% mức tăng giá trị tăng thêm")
        detail_text = f"; {'; '.join(details)}" if details else ""
        statements.append(
            f"Trong {period_label}, khu vực {area_label} tăng {format_vi(growth)}% so với cùng kỳ"
            f"{detail_text} — {_status_clause(latest_ytd, source)}."
        )

        subsector_rows = [
            row for row in sector_rows
            if row.get("cap_phan_tich") == "9m_subsector"
            and row.get("ky") == latest_ytd.get("ky")
            and _number(row.get("tang_truong_gdp_thuc_yoy_pct")) is not None
            and str(row.get("hoat_dong_kinh_te") or "").strip()
        ]
        if subsector_rows:
            top = max(
                subsector_rows,
                key=lambda row: (
                    _number(row.get("tang_truong_gdp_thuc_yoy_pct"))
                    if _number(row.get("tang_truong_gdp_thuc_yoy_pct")) is not None
                    else -math.inf
                ),
            )
            top_growth = _number(top.get("tang_truong_gdp_thuc_yoy_pct"))
            activity = str(top.get("hoat_dong_kinh_te")).strip()
            statements.append(
                f"Trong các phân ngành của {area_label} trong {period_label}, "
                f"{activity} tăng nhanh nhất, đạt {format_vi(top_growth)}% so với cùng kỳ — {_status_clause(top, source)}."
            )

    quarter_rows = [
        row for row in sector_rows
        if row.get("cap_phan_tich") == "q3_broad"
        and _sector_year(row) is not None
        and _number(row.get("tang_truong_gdp_thuc_yoy_pct")) is not None
    ]
    latest_quarter = max(quarter_rows, key=_sector_period_order) if quarter_rows else None
    if latest_quarter is not None:
        period_label = str(latest_quarter.get("ky_hien_thi") or latest_quarter.get("ky") or "").strip()
        growth = _number(latest_quarter.get("tang_truong_gdp_thuc_yoy_pct"))
        contribution_share = _number(latest_quarter.get("ty_trong_dong_gop_tang_truong_pct"))
        contribution_text = (
            f"; đóng góp {format_vi(contribution_share)}% mức tăng giá trị tăng thêm"
            if contribution_share is not None else ""
        )
        statements.append(
            f"{period_label}, khu vực {area_label} tăng {format_vi(growth)}% so với cùng kỳ"
            f"{contribution_text} — {_status_clause(latest_quarter, source)}."
        )
    return statements

def _retail_fdi(data: Mapping[str, Any]) -> list[str]:
    statements: list[str] = []
    retail_source = _source(data, "retail_source", "NSO")
    retail_rows = _monthly_rows(
        data.get("retail_rows"),
        ("tong_muc_ban_le_vnd", "tang_truong_danh_nghia_yoy_pct", "tang_truong_thuc_yoy_luy_ke_pct"),
    )
    if retail_rows:
        period = max(retail_rows)
        row = retail_rows[period]
        total = _number(row.get("tong_muc_ban_le_vnd"))
        nominal_yoy = _number(row.get("tang_truong_danh_nghia_yoy_pct"))
        real_ytd = _number(row.get("tang_truong_thuc_yoy_luy_ke_pct"))
        if total is not None:
            details: list[str] = []
            if nominal_yoy is not None:
                details.append(f"danh nghĩa {_format_signed_vi(nominal_yoy)}% cùng kỳ")
            if real_ytd is not None:
                details.append(f"thực lũy kế {_format_signed_vi(real_ytd)}%")
            detail_text = f"; tăng {'; '.join(details)}" if details else ""
            statements.append(
                f"Tháng {_month_label(period)}, tổng mức bán lẻ đạt "
                f"{format_vi(total / 1_000_000_000_000)} nghìn tỷ VND giá hiện hành"
                f"{detail_text} — {_status_clause(row, retail_source)}."
            )

    fdi_source = _source(data, "fdi_source", "NSO")
    fdi_rows = _monthly_rows(
        data.get("fdi_rows"),
        (
            "von_fdi_dang_ky_tong_hop_usd",
            "von_fdi_thuc_hien_luy_ke_usd",
            "tang_truong_dang_ky_yoy_pct",
            "tang_truong_thuc_hien_yoy_pct",
        ),
    )
    if fdi_rows:
        period = max(fdi_rows)
        row = fdi_rows[period]
        registered = _number(row.get("von_fdi_dang_ky_tong_hop_usd"))
        realized = _number(row.get("von_fdi_thuc_hien_luy_ke_usd"))
        registered_growth = _number(row.get("tang_truong_dang_ky_yoy_pct"))
        realized_growth = _number(row.get("tang_truong_thuc_hien_yoy_pct"))
        date_label = _date_label(row.get("thoi_gian")) or _month_label(period)
        period_name = str(row.get("ky_bao_cao") or "").strip()
        if period_name == "9_thang":
            period_name = f"lũy kế 9 tháng/{period[0]}"
        elif period_name:
            period_name = f"lũy kế {period_name}/{period[0]}"
        else:
            period_name = f"lũy kế đến {date_label}"
        parts: list[str] = []
        if registered is not None:
            text = f"đăng ký {format_vi(registered / 1_000_000_000)} tỷ USD"
            if registered_growth is not None:
                text += f", {_format_signed_vi(registered_growth)}% cùng kỳ"
            parts.append(text)
        if realized is not None:
            text = f"thực hiện {format_vi(realized / 1_000_000_000)} tỷ USD"
            if realized_growth is not None:
                text += f", {_format_signed_vi(realized_growth)}% cùng kỳ"
            parts.append(text)
        if parts:
            statements.append(
                f"FDI {period_name} ghi nhận {'; '.join(parts)} — {_status_clause(row, fdi_source)}."
            )
    return statements

def _regional(data: Mapping[str, Any]) -> list[str]:
    rows = data.get("grdp_rows")
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        return []

    provinces_by_year: dict[int, list[dict[str, Any]]] = {}
    regions_by_year: dict[int, list[dict[str, Any]]] = {}
    for item in rows:
        if not isinstance(item, Mapping):
            continue
        year = _year(item.get("nam"))
        value = _number(item.get("quy_mo_grdp_vnd"))
        if year is None or value is None:
            continue
        row = dict(item)
        if row.get("loai_dia_ban") == _REGIONAL_PROVINCE_TYPE and str(row.get("ma_tinh") or "").strip():
            provinces_by_year.setdefault(year, []).append(row)
        elif row.get("loai_dia_ban") == _REGIONAL_TYPE and str(row.get("ma_vung_kinh_te") or "").strip():
            regions_by_year.setdefault(year, []).append(row)

    complete_years: list[int] = []
    for year in set(provinces_by_year).intersection(regions_by_year):
        province_rows = provinces_by_year[year]
        region_rows = regions_by_year[year]
        province_codes = {str(row.get("ma_tinh")).strip() for row in province_rows}
        region_codes = {str(row.get("ma_vung_kinh_te")).strip() for row in region_rows}
        if (
            len(province_rows) == _REGIONAL_EXPECTED_PROVINCES
            and len(province_codes) == _REGIONAL_EXPECTED_PROVINCES
            and len(region_rows) == _REGIONAL_EXPECTED_REGIONS
            and len(region_codes) == _REGIONAL_EXPECTED_REGIONS
        ):
            complete_years.append(year)
    if not complete_years:
        return []

    year = max(complete_years)
    source = _source(data, "source", "NSO PXWeb")
    statements: list[str] = []
    province_rows = provinces_by_year[year]
    province_total = sum(
        value for row in province_rows
        if (value := _number(row.get("quy_mo_grdp_vnd"))) is not None
    )
    ranked_provinces = sorted(
        province_rows,
        key=lambda row: _number(row.get("quy_mo_grdp_vnd")) or -math.inf,
        reverse=True,
    )
    if province_total > 0 and len(ranked_provinces) >= 5:
        top_three = ranked_provinces[:3]
        top_five = ranked_provinces[:5]
        status_clause = _status_clause(top_five[0], source)
        leaders = ", ".join(
            f"{str(row.get('ten_tinh')).strip()} "
            f"{format_vi((_number(row.get('quy_mo_grdp_vnd')) or 0) / 1000)}"
            for row in top_three
        )
        top_five_share = sum(
            _number(row.get("quy_mo_grdp_vnd")) or 0
            for row in top_five
        ) / province_total * 100
        statements.append(
            f"Năm {year}, ba tỉnh/thành có quy mô GRDP cao nhất trong phạm vi 63 đơn vị truyền thống là "
            f"{leaders} nghìn tỷ VND; nhóm 5 địa phương đầu chiếm "
            f"{format_vi(top_five_share)}% tổng GRDP — {status_clause}."
        )

    region_rows = regions_by_year[year]
    region_total = sum(
        value for row in region_rows
        if (value := _number(row.get("quy_mo_grdp_vnd"))) is not None
    )
    if region_total > 0 and len(region_rows) == _REGIONAL_EXPECTED_REGIONS:
        top_region = max(
            region_rows,
            key=lambda row: _number(row.get("quy_mo_grdp_vnd")) or -math.inf,
        )
        region_value = _number(top_region.get("quy_mo_grdp_vnd"))
        if region_value is not None:
            statements.append(
                f"Trong 6 vùng thống kê năm {year}, {str(top_region.get('ten_tinh')).strip()} "
                f"đứng đầu với {format_vi(region_value / region_total * 100)}% "
                f"tổng quy mô GRDP vùng — {_status_clause(top_region, source)}."
            )
    return statements

def _training_model_winners(
    rows: Any,
    horizon_column: str,
    period_start_column: str,
    period_end_column: str,
) -> list[dict[str, Any]]:
    """Find the lowest-MAPE model at each tested horizon without recomputing scores."""
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        return []
    groups: dict[int, list[dict[str, Any]]] = {}
    for item in rows:
        if not isinstance(item, Mapping):
            continue
        horizon = _year(item.get(horizon_column))
        mape = _number(item.get("MAPE_pct"))
        if horizon is None or horizon <= 0 or mape is None:
            continue
        groups.setdefault(horizon, []).append(dict(item))

    winners: list[dict[str, Any]] = []
    for horizon, candidates in sorted(groups.items()):
        model_names = [str(row.get("mo_hinh") or "").strip() for row in candidates]
        if len(model_names) != len(set(model_names)):
            continue
        winner = min(candidates, key=lambda row: (_number(row.get("MAPE_pct")) if _number(row.get("MAPE_pct")) is not None else math.inf))
        winner["horizon"] = horizon
        winner["period_start"] = winner.get(period_start_column)
        winner["period_end"] = winner.get(period_end_column)
        winners.append(winner)
    return winners


def _training_lab(data: Mapping[str, Any]) -> list[str]:
    statements: list[str] = []
    source = _source(data, "source", "V-MEST backtest artifacts")
    annual = _training_model_winners(
        data.get("annual_rows"),
        "chan_troi_nam",
        "nam_dau",
        "nam_cuoi",
    )
    if annual:
        details = "; ".join(
            f"{row['horizon']} năm — "
            f"{_MODEL_LABELS.get(str(row.get('mo_hinh')), str(row.get('mo_hinh')))}: "
            f"MAPE {format_vi(_number(row.get('MAPE_pct')) or 0)}%; "
            f"{row.get('so_diem_kiem_thu')} lượt kiểm thử, "
            f"{row.get('period_start')}–{row.get('period_end')}"
            for row in annual
        )
        statements.append(
            f"Backtest GDP năm theo cửa sổ mở rộng, ngoài mẫu — MAPE thấp nhất: "
            f"{details} — {source}."
        )

    quarterly = _training_model_winners(
        data.get("quarterly_rows"),
        "chan_troi_quy",
        "ky_dau",
        "ky_cuoi",
    )
    if quarterly:
        details = "; ".join(
            f"{row['horizon']} quý — "
            f"{_MODEL_LABELS.get(str(row.get('mo_hinh')), str(row.get('mo_hinh')))}: "
            f"MAPE {format_vi(_number(row.get('MAPE_pct')) or 0)}%; "
            f"{row.get('so_diem_kiem_thu')} lượt kiểm thử, "
            f"{row.get('period_start')}–{row.get('period_end')}"
            for row in quarterly
        )
        statements.append(
            f"Backtest GDP quý theo cửa sổ mở rộng, ngoài mẫu — MAPE thấp nhất: "
            f"{details} — {source}."
        )

    annual_rows = data.get("annual_rows")
    one_year = [
        row for row in annual_rows
        if isinstance(row, Mapping) and _number(row.get("chan_troi_nam")) == 1
    ] if isinstance(annual_rows, Sequence) and not isinstance(annual_rows, (str, bytes)) else []
    has_neural = any(
        str(row.get("mo_hinh")) in {"GRU_logGDP", "LSTM_logGDP"}
        for row in one_year if isinstance(row, Mapping)
    )
    if has_neural:
        statements.append(
            "GRU/LSTM chỉ mang tính thăm dò với 41 quan sát GDP năm 1985–2025."
        )
    return statements

def _hp_cycle(data: Mapping[str, Any]) -> list[str]:
    """Summarize a selected precomputed HP series without refitting the filter."""
    by_year = _annual_rows(
        data.get("hp_rows"),
        (
            "gdp_thuc_quan_sat_usd_2015",
            "gdp_xu_huong_hp_usd_2015",
            "chu_ky_hp_pct_so_voi_xu_huong",
        ),
    )
    first_year = _year(data.get("from_year"))
    last_year = _year(data.get("to_year"))
    records = [
        (year, by_year[year]) for year in sorted(by_year)
        if (first_year is None or year >= first_year)
        and (last_year is None or year <= last_year)
        and _number(by_year[year].get("gdp_xu_huong_hp_usd_2015")) is not None
    ]
    if not records:
        return []

    source = _source(data, "source", "World Bank WDI; HP filter λ=6,25")
    statements: list[str] = []
    start_year, first = records[0]
    end_year, last = records[-1]
    first_trend = _number(first.get("gdp_xu_huong_hp_usd_2015"))
    last_trend = _number(last.get("gdp_xu_huong_hp_usd_2015"))
    if first_trend is not None and last_trend is not None and first_trend > 0:
        change_pct = (last_trend / first_trend - 1) * 100
        statements.append(
            f"Xu hướng HP tăng {format_vi(change_pct)}% từ năm {start_year} đến "
            f"năm {end_year}; chuỗi tính bằng USD cố định năm 2015 "
            f"(nguồn {source})."
        )

    latest_cycle = _number(last.get("chu_ky_hp_pct_so_voi_xu_huong"))
    if latest_cycle is not None:
        threshold = HP_NEAR_TREND_THRESHOLD_PCT
        if latest_cycle > threshold:
            position = "cao hơn xu hướng HP"
        elif latest_cycle < -threshold:
            position = "thấp hơn xu hướng HP"
        else:
            position = "nằm trong ngưỡng gần xu hướng HP"
        statements.append(
            f"Năm {end_year}, GDP thực quan sát lệch {_format_signed_vi(latest_cycle)}% "
            f"so với xu hướng và {position}; ngưỡng hiển thị gần xu hướng là "
            f"±{format_vi(threshold)}% (nguồn {source})."
        )

    cycle_rows = [
        (year, _number(row.get("chu_ky_hp_pct_so_voi_xu_huong")))
        for year, row in records
        if _number(row.get("chu_ky_hp_pct_so_voi_xu_huong")) is not None
    ]
    if cycle_rows:
        high_year, high_value = max(cycle_rows, key=lambda item: item[1])
        low_year, low_value = min(cycle_rows, key=lambda item: item[1])
        statements.append(
            f"Trong giai đoạn {records[0][0]}–{records[-1][0]}, độ lệch chu kỳ lớn nhất "
            f"là {_format_signed_vi(high_value)}% năm {high_year}; nhỏ nhất là "
            f"{_format_signed_vi(low_value)}% năm {low_year} (nguồn {source})."
        )

    if len(records) >= 6:
        midpoint = len(records) // 2
        subperiods = (records[:midpoint], records[midpoint:])
        rates: list[tuple[int, int, float]] = []
        for period in subperiods:
            start_value = _number(period[0][1].get("gdp_xu_huong_hp_usd_2015"))
            end_value = _number(period[-1][1].get("gdp_xu_huong_hp_usd_2015"))
            intervals = len(period) - 1
            if start_value is not None and end_value is not None and start_value > 0 and intervals > 0:
                rate = ((end_value / start_value) ** (1 / intervals) - 1) * 100
                rates.append((period[0][0], period[-1][0], rate))
        if len(rates) == 2:
            statements.append(
                f"Tốc độ tăng bình quân năm của xu hướng HP lần lượt là "
                f"{format_vi(rates[0][2])}% giai đoạn {rates[0][0]}–{rates[0][1]} "
                f"và {format_vi(rates[1][2])}% giai đoạn {rates[1][0]}–{rates[1][1]} "
                f"(nguồn {source})."
            )
    return statements


def _activity_comparison(data: Mapping[str, Any]) -> list[str]:
    """Describe only the currently displayed activities and preserve each unit."""
    rows = data.get("rows")
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        return []
    rows = [dict(row) for row in rows if isinstance(row, Mapping)]
    if not rows:
        return []

    source = _source(data, "source", "NSO")
    period = str(data.get("period_label") or data.get("period") or "kỳ đang chọn")
    mode = str(data.get("mode") or "annual")
    level = str(data.get("level") or "activity")
    activity_rows = [row for row in rows if row.get("category_type") != "gdp_item"]
    statements: list[str] = []

    def label(row: Mapping[str, Any]) -> str:
        return str(row.get("activity") or "Hoạt động chưa xác định").strip()

    def status(row: Mapping[str, Any]) -> str:
        return _status_clause({"trang_thai": row.get("status")}, source)

    def entity(row: Mapping[str, Any]) -> str:
        return "Khu vực" if row.get("category_type") == "sector" else "Hoạt động"

    growth_rows = [row for row in activity_rows if _number(row.get("real_growth_pct")) is not None]
    contribution_rows = [row for row in activity_rows if _number(row.get("growth_contribution")) is not None]
    fastest = max(growth_rows, key=lambda row: _number(row.get("real_growth_pct")) if _number(row.get("real_growth_pct")) is not None else -math.inf) if growth_rows else None
    slowest = min(growth_rows, key=lambda row: _number(row.get("real_growth_pct")) if _number(row.get("real_growth_pct")) is not None else math.inf) if growth_rows else None
    contribution_leader = max(
        contribution_rows,
        key=lambda row: _number(row.get("growth_contribution")) if _number(row.get("growth_contribution")) is not None else -math.inf,
    ) if contribution_rows else None

    if mode == "annual":
        size_rows = [row for row in activity_rows if _number(row.get("nominal_gdp")) is not None]
        largest = max(size_rows, key=lambda row: _number(row.get("nominal_gdp")) if _number(row.get("nominal_gdp")) is not None else -math.inf) if size_rows else None
        if largest is not None:
            share = _number(largest.get("gdp_share_pct"))
            share_clause = f", tỷ trọng {format_vi(share)}%" if share is not None else ""
            statements.append(
                f"{entity(largest)} có GDP hiện hành lớn nhất trong phạm vi đang xem ở {period}: "
                f"{label(largest)} đạt {format_vi(_number(largest.get('nominal_gdp')) or 0)} tỷ VND"
                f"{share_clause} — {status(largest)}."
            )

        if fastest is not None and contribution_leader is not None:
            growth = _number(fastest.get("real_growth_pct")) or 0
            contribution = _number(contribution_leader.get("growth_contribution")) or 0
            ranking = "cùng đứng đầu ở cả hai chỉ tiêu" if label(fastest) == label(contribution_leader) else "hai chỉ tiêu có đơn vị và thứ hạng riêng"
            statements.append(
                f"Ở {period}, tăng trưởng GDP thực cao nhất là {label(fastest)} với {format_vi(growth)}%; "
                f"đóng góp lớn nhất là {label(contribution_leader)} với "
                f"{_format_signed_vi(contribution)} điểm phần trăm; {ranking} — "
                f"{status(fastest)}; {status(contribution_leader)}."
            )

        negative_contributions = [
            row for row in contribution_rows if (_number(row.get("growth_contribution")) or 0) < 0
        ]
        if negative_contributions:
            negative = min(negative_contributions, key=lambda row: _number(row.get("growth_contribution")) or 0)
            statements.append(
                f"Trong các dòng đang xem ở {period}, đóng góp âm thấp nhất thuộc {label(negative)}: "
                f"{_format_signed_vi(_number(negative.get('growth_contribution')) or 0)} điểm phần trăm — {status(negative)}."
            )
        elif slowest is not None:
            statements.append(
                f"Mức tăng trưởng GDP thực thấp nhất trong phạm vi đang xem ở {period} là "
                f"{label(slowest)} với {format_vi(_number(slowest.get('real_growth_pct')) or 0)}% — {status(slowest)}."
            )

        prior_rows = data.get("comparison_rows")
        prior_by_key = {
            (row.get("sector_key"), row.get("activity")): row
            for row in prior_rows
            if isinstance(row, Mapping)
        } if isinstance(prior_rows, Sequence) and not isinstance(prior_rows, (str, bytes)) else {}
        changes: list[tuple[float, Mapping[str, Any], Mapping[str, Any]]] = []
        for row in activity_rows:
            previous = prior_by_key.get((row.get("sector_key"), row.get("activity")))
            current_share = _number(row.get("gdp_share_pct"))
            previous_share = _number(previous.get("gdp_share_pct")) if previous else None
            if previous is not None and current_share is not None and previous_share is not None:
                changes.append((current_share - previous_share, row, previous))
        year = _year(data.get("period"))
        if changes and year is not None:
            change, current, previous = max(changes, key=lambda item: abs(item[0]))
            statements.append(
                f"Tỷ trọng GDP hiện hành của {label(current)} thay đổi {_format_signed_vi(change)} điểm phần trăm "
                f"từ năm {year - 5} đến {year}; {_status_pair_clause({'trang_thai': current.get('status')}, {'trang_thai': previous.get('status')}, year, year - 5, source)}."
            )
        return statements[:4]

    if fastest is not None and contribution_leader is not None:
        share_name = "đóng góp vào mức tăng tổng giá trị tăng thêm"
        share_value = _number(contribution_leader.get("growth_contribution")) or 0
        statements.append(
            f"Trong {period}, tăng trưởng GDP thực cao nhất là {label(fastest)} với "
            f"{format_vi(_number(fastest.get('real_growth_pct')) or 0)}%; {share_name} cao nhất là "
            f"{label(contribution_leader)} với {format_vi(share_value)}% — "
            f"{status(fastest)}; {status(contribution_leader)}."
        )
    if slowest is not None:
        statements.append(
            f"Mức tăng trưởng GDP thực thấp nhất trong phạm vi đang xem ở {period} là "
            f"{label(slowest)} với {format_vi(_number(slowest.get('real_growth_pct')) or 0)}% — {status(slowest)}."
        )
    share_rows = [row for row in activity_rows if _number(row.get("gdp_share_pct")) is not None]
    if share_rows:
        largest_share = max(share_rows, key=lambda row: _number(row.get("gdp_share_pct")) or -math.inf)
        statements.append(
            f"Tỷ trọng GDP 9 tháng theo bảng nguồn cao nhất trong phạm vi đang xem là "
            f"{label(largest_share)} với {format_vi(_number(largest_share.get('gdp_share_pct')) or 0)}% — {status(largest_share)}."
        )
    return statements[:4]


def generate_insights(section_id: str, data: Mapping[str, Any]) -> list[str]:
    """Generate deterministic, non-causal insight sentences from supplied rows."""
    if not isinstance(data, Mapping):
        return []
    if section_id == "overview":
        return _overview(data)
    if section_id == "gdp-real-structure":
        return _gdp_real_structure(data)
    if section_id == "macro":
        return _macro(data)
    if section_id == "growth-drivers":
        return _growth_drivers(data)
    if section_id == "trade":
        return _trade(data)
    if section_id in _SECTOR_SECTION_LABELS:
        return _sector_insights(section_id, data)
    if section_id == "retail-fdi":
        return _retail_fdi(data)
    if section_id == "regional":
        return _regional(data)
    if section_id == "models":
        return _training_lab(data)
    if section_id == "hp-cycle":
        return _hp_cycle(data)
    if section_id == "activity-comparison":
        return _activity_comparison(data)
    raise ValueError(f"Unsupported insight section: {section_id}")
