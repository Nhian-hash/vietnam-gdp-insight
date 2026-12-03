"""Prepare comparable, source-backed economic activity views for V-MEST."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any


_REAL_SECTOR_CODES = {
    "agriculture": "nong_nghiep",
    "industry": "cong_nghiep_xay_dung",
    "services": "dich_vu",
}
_SECTOR_LABELS = {
    "agriculture": "Nông, lâm, thủy sản",
    "industry": "Công nghiệp và xây dựng",
    "services": "Dịch vụ",
}
_AREA_FILTERS = {"all", "agriculture", "industry", "services"}
_SORT_COLUMNS = {
    "nominal": "nominal_gdp",
    "share": "gdp_share_pct",
    "growth": "real_growth_pct",
    "contribution": "growth_contribution",
}
_STATUS_LABELS = {
    "uoc_tinh": "ước tính",
    "so_bo": "sơ bộ",
    "chinh_thuc": "chính thức",
    "chinh_thuc_theo_bang_nguon": "chính thức theo bảng nguồn",
    "cong_bo_chinh_thuc_nso": "công bố chính thức NSO",
    "uoc_tinh_chinh_thuc": "ước tính chính thức",
    "uoc_tinh_luy_ke_chinh_thuc": "ước tính lũy kế chính thức",
    "theo_bang_nguon": "theo bảng nguồn",
}


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _status_label(status: Any) -> str:
    text = str(status or "").strip()
    return _STATUS_LABELS.get(text, text.replace("_", " ") or "không ghi trạng thái")


def _all_numeric(rows: Sequence[Mapping[str, Any]], key: str) -> bool:
    return bool(rows) and all(_number(row.get(key)) is not None for row in rows)


def _sum_column(rows: Sequence[Mapping[str, Any]], key: str) -> float | None:
    if not _all_numeric(rows, key):
        return None
    return sum(_number(row.get(key)) or 0 for row in rows)


def _annual_detail_rows(
    annual_rows: Sequence[Mapping[str, Any]], year: int
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for row in annual_rows:
        if int(_number(row.get("nam")) or -1) != year:
            continue
        sector_key = str(row.get("khu_vuc_ma") or "")
        is_tax = sector_key == "taxes"
        result.append({
            "activity": str(row.get("hoat_dong_kinh_te") or "").strip(),
            "sector": "Khoản mục GDP" if is_tax else str(row.get("khu_vuc") or "").strip(),
            "sector_key": sector_key,
            "category_type": "gdp_item" if is_tax else "activity",
            "nominal_gdp": _number(row.get("gdp_hien_hanh_ty_vnd")),
            "gdp_share_pct": _number(row.get("ty_trong_gdp_hien_hanh_pct")),
            "real_growth_pct": _number(row.get("tang_truong_gdp_thuc_yoy_pct")),
            "growth_contribution": _number(row.get("dong_gop_gdp_tang_truong_diem_pct")),
            "contribution_unit": "percentage_point",
            "status": str(row.get("trang_thai") or ""),
            "year": year,
        })
    return result


def _annual_sector_rows(
    annual_rows: Sequence[Mapping[str, Any]],
    real_sector_rows: Sequence[Mapping[str, Any]],
    year: int,
) -> list[dict[str, Any]]:
    detail = _annual_detail_rows(annual_rows, year)
    by_area: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in detail:
        if row["sector_key"] in _REAL_SECTOR_CODES:
            by_area[row["sector_key"]].append(row)

    real_by_code = {
        str(row.get("ma_nganh") or ""): row
        for row in real_sector_rows
        if int(_number(row.get("nam")) or -1) == year
    }
    result: list[dict[str, Any]] = []
    for sector_key, real_code in _REAL_SECTOR_CODES.items():
        components = by_area.get(sector_key, [])
        real_row = real_by_code.get(real_code)
        if not components or real_row is None:
            continue
        status_values = {str(row.get("status") or "") for row in components}
        result.append({
            "activity": _SECTOR_LABELS[sector_key],
            "sector": _SECTOR_LABELS[sector_key],
            "sector_key": sector_key,
            "category_type": "sector",
            "nominal_gdp": _sum_column(components, "nominal_gdp"),
            "gdp_share_pct": _sum_column(components, "gdp_share_pct"),
            "real_growth_pct": _number(real_row.get("tang_truong_yoy_pct")),
            "growth_contribution": _sum_column(components, "growth_contribution"),
            "contribution_unit": "percentage_point",
            "status": str(real_row.get("trang_thai") or next(iter(status_values), "")),
            "year": year,
            "component_count": len(components),
        })

    # Taxes are a GDP item, not a producing sector. Keep the source row separate.
    result.extend(row for row in detail if row["category_type"] == "gdp_item")
    return result


def _partial_rows(
    partial_rows: Sequence[Mapping[str, Any]], period: str, level: str
) -> tuple[list[dict[str, Any]], str, str]:
    matches = [row for row in partial_rows if str(row.get("ky") or "") == period]
    if not matches:
        return [], "sector", ""

    if period.endswith("Q3"):
        selected = [row for row in matches if row.get("cap_phan_tich") == "q3_broad"]
        actual_level = "sector"
    elif level == "activity":
        selected = [row for row in matches if row.get("cap_phan_tich") == "9m_subsector"]
        # The source includes the industry subtotal alongside its component activities.
        # Exclude that subtotal from the detail view to prevent a parent/child double count.
        selected = [
            row for row in selected
            if not (
                str(row.get("khu_vuc_ma")) == "industry"
                and str(row.get("hoat_dong_kinh_te") or "").strip().casefold() == "công nghiệp"
            )
        ]
        actual_level = "activity"
    else:
        selected = [row for row in matches if row.get("cap_phan_tich") == "9m_broad"]
        actual_level = "sector"

    output: list[dict[str, Any]] = []
    for row in selected:
        sector_key = str(row.get("khu_vuc_ma") or "")
        output.append({
            "activity": str(row.get("hoat_dong_kinh_te") or "").strip(),
            "sector": _SECTOR_LABELS.get(sector_key, str(row.get("khu_vuc_ma") or "")),
            "sector_key": sector_key,
            "category_type": "sector" if actual_level == "sector" else "activity",
            "nominal_gdp": None,
            "gdp_share_pct": _number(row.get("ty_trong_gdp_9_thang_pct")),
            "real_growth_pct": _number(row.get("tang_truong_gdp_thuc_yoy_pct")),
            "growth_contribution": _number(row.get("ty_trong_dong_gop_tang_truong_pct")),
            "contribution_unit": "share_of_total_gva_growth_pct",
            "status": str(row.get("trang_thai") or ""),
            "period": period,
            "period_label": str(row.get("ky_hien_thi") or period),
            "source_url": str(row.get("nguon_url") or ""),
            "coverage_level": str(row.get("cap_phan_tich") or ""),
        })
    label = str(matches[0].get("ky_hien_thi") or period)
    return output, actual_level, label


def _available_periods(
    annual_rows: Sequence[Mapping[str, Any]], partial_rows: Sequence[Mapping[str, Any]], latest_year: int | None
) -> list[dict[str, Any]]:
    options: list[dict[str, Any]] = []
    years = sorted({int(value) for row in annual_rows if (value := _number(row.get("nam"))) is not None}, reverse=True)
    for year in years:
        year_rows = [row for row in annual_rows if int(_number(row.get("nam")) or -1) == year]
        statuses = {_status_label(row.get("trang_thai")) for row in year_rows if row.get("trang_thai")}
        status = next(iter(statuses)) if len(statuses) == 1 else "số liệu nguồn"
        options.append({"value": str(year), "label": f"Năm {year} · {status}", "mode": "annual", "latest": year == latest_year})
    partial_by_period: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in partial_rows:
        period = str(row.get("ky") or "")
        if period:
            partial_by_period[period].append(row)
    for period, rows in sorted(partial_by_period.items(), reverse=True):
        label = str(rows[0].get("ky_hien_thi") or period)
        options.append({"value": period, "label": f"{label} · ước tính NSO", "mode": "partial", "latest": False})

    def period_order(option: Mapping[str, Any]) -> tuple[int, int, str]:
        value = str(option["value"])
        year = int(value[:4]) if value[:4].isdigit() else -1
        # Within one year, list the latest quarter before its cumulative period,
        # then the annual observation.
        priority = 2 if "Q" in value else 1 if "9M" in value else 0
        return year, priority, value

    return sorted(options, key=period_order, reverse=True)


def _latest_complete_year(
    annual_rows: Sequence[Mapping[str, Any]], real_sector_rows: Sequence[Mapping[str, Any]]
) -> int | None:
    years = sorted({int(value) for row in annual_rows if (value := _number(row.get("nam"))) is not None}, reverse=True)
    expected_real_codes = set(_REAL_SECTOR_CODES.values())
    for year in years:
        rows = [row for row in annual_rows if int(_number(row.get("nam")) or -1) == year]
        if not rows or not all(
            _number(row.get(column)) is not None
            for row in rows
            for column in ("gdp_hien_hanh_ty_vnd", "ty_trong_gdp_hien_hanh_pct", "tang_truong_gdp_thuc_yoy_pct", "dong_gop_gdp_tang_truong_diem_pct")
        ):
            continue
        codes = {
            str(row.get("ma_nganh") or "")
            for row in real_sector_rows
            if int(_number(row.get("nam")) or -1) == year
        }
        if expected_real_codes.issubset(codes):
            return year
    return None


def _normalized_search(value: Any) -> str:
    return str(value or "").strip().casefold()


def _sort_limit(
    rows: list[dict[str, Any]], sort_by: str, direction: str, limit: int
) -> tuple[list[dict[str, Any]], str]:
    if sort_by not in _SORT_COLUMNS:
        raise ValueError("sort_by không được hỗ trợ.")
    if direction not in {"asc", "desc"}:
        raise ValueError("direction phải là asc hoặc desc.")
    if limit not in {0, 5, 10}:
        raise ValueError("limit chỉ nhận 5, 10 hoặc 0 để hiển thị toàn bộ.")

    column = _SORT_COLUMNS[sort_by]
    if not any(_number(row.get(column)) is not None for row in rows):
        sort_by = "contribution" if any(_number(row.get("growth_contribution")) is not None for row in rows) else "growth"
        column = _SORT_COLUMNS[sort_by]
    sign = -1 if direction == "desc" else 1
    rows.sort(key=lambda row: (
        _number(row.get(column)) is None,
        sign * (_number(row.get(column)) or 0),
        _normalized_search(row.get("activity")),
    ))
    return (rows if limit == 0 else rows[:limit]), sort_by


def prepare_activity_comparison(
    annual_rows: Sequence[Mapping[str, Any]],
    real_sector_rows: Sequence[Mapping[str, Any]],
    partial_rows: Sequence[Mapping[str, Any]],
    *,
    period: str = "latest",
    area: str = "all",
    level: str = "activity",
    limit: int = 10,
    sort_by: str = "nominal",
    direction: str = "desc",
    search: str | None = None,
) -> dict[str, Any]:
    """Filter and normalize the official annual and partial activity tables.

    Annual nominal GDP and shares come from the detailed NSO table. Broad-sector
    real growth is sourced from the separate constant-price industry table.
    Partial 2026 contribution values retain their source unit (share of GVA growth).
    """
    if area not in _AREA_FILTERS:
        raise ValueError("area không được hỗ trợ.")
    if level not in {"activity", "sector"}:
        raise ValueError("level phải là activity hoặc sector.")
    if limit not in {0, 5, 10}:
        raise ValueError("limit chỉ nhận 5, 10 hoặc 0 để hiển thị toàn bộ.")

    latest_year = _latest_complete_year(annual_rows, real_sector_rows)
    period_options = _available_periods(annual_rows, partial_rows, latest_year)
    selected_period = str(period or "latest").strip()
    if selected_period == "latest":
        if latest_year is None:
            raise ValueError("Chưa có năm dữ liệu thường niên phù hợp.")
        selected_period = str(latest_year)

    requested_level = level
    if re.fullmatch(r"\d{4}", selected_period):
        year = int(selected_period)
        mode = "annual"
        label = f"Năm {year}"
        all_rows = (
            _annual_sector_rows(annual_rows, real_sector_rows, year)
            if level == "sector"
            else _annual_detail_rows(annual_rows, year)
        )
        contribution_unit = "percentage_point"
        source = "NSO PXWeb · bảng GDP giá hiện hành và bảng GDP giá cố định theo ngành"
        source_files = ["du_lieu_gdp_nganh_chi_tiet.csv"]
        if level == "sector":
            source_files.append("du_lieu_gdp_thuc_theo_nganh.csv")
        if all_rows:
            label = f"Năm {year}"
    elif any(option["value"] == selected_period and option["mode"] == "partial" for option in period_options):
        mode = "partial"
        all_rows, actual_level, label = _partial_rows(partial_rows, selected_period, level)
        level = actual_level
        contribution_unit = "share_of_total_gva_growth_pct"
        source = "Cục Thống kê (NSO)"
        source_files = ["du_lieu_gdp_nganh_chi_tiet_2026.csv"]
    else:
        raise ValueError("Kỳ phân tích không tồn tại trong các tệp dữ liệu hiện có.")

    if area != "all":
        all_rows = [row for row in all_rows if row.get("sector_key") == area]
    query = _normalized_search(search)
    if query:
        all_rows = [
            row for row in all_rows
            if query in _normalized_search(row.get("activity"))
            or query in _normalized_search(row.get("sector"))
        ]

    matching_rows = [dict(row) for row in all_rows]
    sorted_rows, effective_sort = _sort_limit(matching_rows, sort_by, direction, limit)

    comparison_rows: list[dict[str, Any]] = []
    if mode == "annual":
        year = int(selected_period)
        if year - 5 >= min((int(_number(row.get("nam")) or year) for row in annual_rows), default=year):
            prior = (
                _annual_sector_rows(annual_rows, real_sector_rows, year - 5)
                if level == "sector"
                else _annual_detail_rows(annual_rows, year - 5)
            )
            visible_names = {(row.get("sector_key"), row.get("activity")) for row in sorted_rows if row.get("category_type") != "gdp_item"}
            comparison_rows = [row for row in prior if (row.get("sector_key"), row.get("activity")) in visible_names]

    available_levels = ["activity", "sector"] if mode == "annual" else (
        ["sector"] if selected_period.endswith("Q3") else ["activity", "sector"]
    )
    if mode == "partial" and selected_period.endswith("Q3"):
        requested_level = "sector"

    available_sort = [
        key for key, column in _SORT_COLUMNS.items()
        if any(_number(row.get(column)) is not None for row in matching_rows)
    ]
    return {
        "period": selected_period,
        "period_label": label,
        "latest_complete_year": latest_year,
        "mode": mode,
        "level": level,
        "requested_level": requested_level,
        "available_levels": available_levels,
        "area": area,
        "limit": limit,
        "sort_by": effective_sort,
        "direction": direction,
        "search": search or "",
        "available_sort_by": available_sort,
        "total_matching": len(matching_rows),
        "displayed_count": len(sorted_rows),
        "rows": sorted_rows,
        "comparison_rows": comparison_rows,
        "contribution_unit": contribution_unit,
        "source": source,
        "source_files": source_files,
        "available_periods": period_options,
        "partial_note": (
            "Số liệu ước tính; đóng góp là tỷ trọng trong mức tăng tổng giá trị tăng thêm, không phải điểm phần trăm GDP. "
            "Chỉ hiển thị GDP hiện hành hoặc tỷ trọng GDP khi bảng nguồn cung cấp."
            if mode == "partial"
            else "Đóng góp tính bằng điểm phần trăm theo bảng nguồn; thuế sản phẩm được giữ riêng, không xếp là ngành sản xuất."
        ),
        "detail_note": (
            "Danh sách hoạt động 9 tháng theo công bố của NSO; dòng tổng Công nghiệp được loại khỏi chế độ chi tiết để tránh trùng với hoạt động thành phần. "
            "Danh sách này không bao quát toàn bộ hoạt động của nền kinh tế."
            if mode == "partial" and level == "activity"
            else ""
        ),
    }
