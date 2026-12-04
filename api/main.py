"""FastAPI service for the V-MEST Vietnam GDP dashboard and data."""
from __future__ import annotations

import csv
import hashlib
from html import escape as html_escape
import io
import json
import math
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs
import zipfile
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse, Response
from data_paths import data_path
from api.activity_comparison import prepare_activity_comparison
from api.insights import (
    REAL_GDP_SOURCE,
    SECTOR_SOURCE,
    SUPPORTED_INSIGHT_SECTIONS,
    generate_insights,
)
from api.insight_config import HP_NEAR_TREND_THRESHOLD_PCT


ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data"
API_PREFIX = "/api/v1"
VERSION_ID_PATTERN = re.compile(r"(?:gdp-[0-9a-f]{12}|gdp-\d{8}-[0-9a-f]{6})")
VERSION_FILE = ROOT / "data_version_manifest.json"
ANALYSIS_FILE = ROOT / "analysis_manifest.json"
_DASHBOARD_DATA_CACHE: tuple[tuple[int, int], dict[str, Any]] | None = None

DATASET_INFO: dict[str, dict[str, str]] = {
    "du_lieu_gdp_tong_hop.csv": {
        "title": "GDP Việt Nam tổng hợp",
        "frequency": "annual",
        "source": "World Bank WDI và NSO",
        "description": "GDP danh nghĩa và GDP thực theo năm; giữ rõ khác biệt về giá hiện hành và giá cố định.",
    },
    "du_lieu_gdp_thuc_va_tang_truong.csv": {
        "title": "GDP thực và tăng trưởng",
        "frequency": "annual",
        "source": "World Bank WDI",
        "description": "GDP thực USD giá cố định 2015 và tăng trưởng GDP thực quan sát.",
    },
    "du_lieu_gdp_nganh_chi_tiet.csv": {
        "title": "GDP theo hoạt động kinh tế",
        "frequency": "annual",
        "source": "NSO PXWeb E03.04-07",
        "description": "Giá trị hiện hành, giá cố định, tỷ trọng và chỉ số tăng trưởng theo ngành công bố.",
    },
    "du_lieu_gdp_nganh_chi_tiet_2026.csv": {
        "title": "GDP ngành quý III và 9 tháng 2026",
        "frequency": "quarterly / year-to-date",
        "source": "Thông cáo NSO quý III và 9 tháng 2026",
        "description": "Số ước tính quý và lũy kế; không phải GDP cả năm hay quy mô GDP danh nghĩa.",
    },
    "du_lieu_gdp_nganh_chi_tiet.csv": {
        "title": "GDP theo 3 khu vực và hoạt động kinh tế",
        "frequency": "annual",
        "source": "NSO PXWeb E03.04-07",
        "description": "Giá trị GDP danh nghĩa, giá trị GDP thực theo bảng nguồn, tăng trưởng và đóng góp; các cấp hoạt động được giữ nguyên để tránh cộng trùng.",
    },
    "du_lieu_tang_truong_gdp_quy.csv": {
        "title": "Tăng trưởng GDP theo quý",
        "frequency": "quarterly",
        "source": "NSO",
        "description": "Tăng trưởng so với cùng kỳ; không chuyển thành mức GDP quý.",
    },
    "du_lieu_du_bao_gdp_thuc_den_2030.csv": {
        "title": "Dự báo GDP thực đến 2030",
        "frequency": "annual forecast",
        "source": "Mô hình nội bộ, huấn luyện trên World Bank WDI đến 2025",
        "description": "Kịch bản ngoài mẫu của các mô hình; không phải số liệu hay dự báo chính thức.",
    },
    "du_lieu_grdp_63_tinh_thanh.csv": {
        "title": "GRDP địa phương và vùng",
        "frequency": "annual",
        "source": "NSO PXWeb; ước tính theo GRDP/người và dân số bình quân",
        "description": "63 đơn vị địa lý truyền thống và sáu vùng thống kê; không cộng tỉnh và vùng cùng lúc.",
    },
    "du_lieu_chi_so_kinh_te_hang_nam.csv": {
        "title": "Chỉ số kinh tế vĩ mô hằng năm",
        "frequency": "annual",
        "source": "NSO, World Bank, IMF và FRED; xem manifest nguồn",
        "description": "GDP, thương mại, CPI, FDI, bán lẻ và tỷ giá; có cột trạng thái và đơn vị.",
    },
    "du_lieu_cpi_phan_tich_thang.csv": {
        "title": "CPI và lạm phát theo tháng",
        "frequency": "monthly",
        "source": "NSO PXWeb; số 2026 tái tạo từ mức tăng CPI đã công bố",
        "description": "Chỉ số CPI và biến động tháng/năm; cờ trạng thái phân biệt quan sát và giá trị tái tạo.",
    },
    "du_lieu_xuat_nhap_khau_thang_2026.csv": {
        "title": "Xuất nhập khẩu năm 2026",
        "frequency": "monthly",
        "source": "NSO",
        "description": "Số sơ bộ tháng 1–9/2026; giữ nguyên trạng thái nguồn.",
    },
    "du_lieu_xuat_nhap_khau_thang.csv": {
        "title": "Xuất nhập khẩu theo tháng",
        "frequency": "monthly",
        "source": "Thông cáo NSO",
        "description": "Chuỗi nhiều năm; kỳ mới nhất được trích từ thông cáo, có trạng thái và URL nguồn.",
    },
    "du_lieu_ban_le_tieu_dung_thang.csv": {
        "title": "Bán lẻ tiêu dùng theo tháng",
        "frequency": "monthly",
        "source": "Thông cáo NSO",
        "description": "Chuỗi nhiều năm; tăng trưởng thực được lưu theo lũy kế đúng cách công bố.",
    },
    "du_lieu_fdi_luy_ke.csv": {
        "title": "FDI lũy kế theo kỳ báo cáo",
        "frequency": "monthly / year-to-date",
        "source": "Thông cáo NSO",
        "description": "Vốn FDI đăng ký tổng hợp và vốn thực hiện lũy kế, có URL nguồn từng kỳ.",
    },
    "du_lieu_san_xuat_iip_thang_2026.csv": {
        "title": "Chỉ số sản xuất công nghiệp năm 2026",
        "frequency": "monthly",
        "source": "NSO",
        "description": "IIP theo chỉ số gốc 2015=100; không đồng nhất với giá trị tăng thêm ngành.",
    },
    "du_lieu_san_xuat_iip_tang_truong_thang.csv": {
        "title": "Tăng trưởng IIP theo tháng",
        "frequency": "monthly",
        "source": "Thông cáo NSO",
        "description": "Mức tăng theo tháng, cùng kỳ và lũy kế; tách khỏi chuỗi mức chỉ số IIP.",
    },
    "auto_refresh_lineage.csv": {
        "title": "Nguồn gốc dữ liệu cập nhật tự động",
        "frequency": "release-based",
        "source": "NSO",
        "description": "URL thông cáo và SHA-256 nội dung được dùng để cập nhật từng kỳ dữ liệu.",
    },
}

SECTORS: dict[str, str] = {
    "agriculture": "Nông, lâm, thủy sản",
    "industry": "Công nghiệp và xây dựng",
    "services": "Dịch vụ",
}


def read_manifest(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def csv_path(file_name: str) -> Path:
    """Resolve a cataloged CSV while keeping the public filename stable."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+\.csv", file_name):
        raise HTTPException(status_code=404, detail="Không tìm thấy bộ dữ liệu.")
    try:
        path = data_path(file_name)
    except (FileNotFoundError, ValueError, FileExistsError) as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy bộ dữ liệu.") from exc
    if not path.is_file() or DATA_ROOT.resolve() not in path.resolve().parents:
        raise HTTPException(status_code=404, detail="Không tìm thấy bộ dữ liệu.")
    return path


def number_or_text(value: str | None) -> Any:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    if re.fullmatch(r"-?(0|[1-9]\d*)", text):
        try:
            return int(text)
        except ValueError:
            return text
    try:
        numeric = float(text)
    except ValueError:
        return text
    return numeric if math.isfinite(numeric) else None


def read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, Any]]]:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            columns = list(reader.fieldnames or [])
            rows = [
                {key: number_or_text(value) for key, value in row.items() if key is not None}
                for row in reader
            ]
    except (OSError, csv.Error) as exc:
        raise HTTPException(status_code=500, detail=f"Không đọc được {path.name}.") from exc
    return columns, rows


def year_of(row: dict[str, Any]) -> int | None:
    for key in ("nam", "year", "nam_du_bao"):
        value = row.get(key)
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            return int(value)
    for key in ("thoi_gian", "date", "period", "time"):
        value = row.get(key)
        if isinstance(value, str):
            match = re.match(r"(\d{4})", value)
            if match:
                return int(match.group(1))
    return None


def latest_row(file_name: str, year_field: str = "nam") -> dict[str, Any] | None:
    _, rows = read_csv_rows(csv_path(file_name))
    valid = [row for row in rows if year_of({**row, "nam": row.get(year_field)}) is not None]
    return max(valid, key=lambda row: year_of({**row, "nam": row.get(year_field)}) or 0) if valid else None


def data_cutoff() -> dict[str, Any]:
    return read_manifest(VERSION_FILE).get("data_cutoff", {})


def dataset_description(file_name: str, path: Path) -> dict[str, Any]:
    columns, rows = read_csv_rows(path)
    info = DATASET_INFO.get(file_name, {})
    catalog = read_manifest(DATA_ROOT / "catalog.json").get("files", {}).get(file_name, {})
    return {
        "file": file_name,
        "path": path.relative_to(ROOT).as_posix(),
        "title": info.get("title", file_name.removesuffix(".csv").replace("_", " ")),
        "frequency": info.get("frequency", "xem trường thời gian trong dữ liệu"),
        "source": info.get("source", catalog.get("source", "Xem data/catalog.json.")),
        "description": info.get("description", "Dữ liệu thực tế được giữ kèm đơn vị, trạng thái hoặc ghi chú nguồn khi có."),
        "columns": columns,
        "rows": len(rows),
        "bytes": path.stat().st_size,
    }


def catalogued_csv(dataset_path: str) -> Path:
    """Resolve a candidate target only when it is an existing catalogued CSV."""
    catalog = read_manifest(DATA_ROOT / "catalog.json").get("files", {})
    if not isinstance(catalog, dict):
        raise HTTPException(status_code=503, detail="Danh mục dữ liệu hiện không đọc được.")
    matched = None
    for record in catalog.values():
        if isinstance(record, dict) and record.get("path") == dataset_path:
            matched = record
            break
    if not matched or not isinstance(dataset_path, str) or not dataset_path.endswith(".csv"):
        raise HTTPException(status_code=404, detail="Chỉ có thể kiểm tra một tệp CSV đang có trong danh mục.")
    target = (ROOT / dataset_path).resolve()
    if DATA_ROOT.resolve() not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp dữ liệu hiện hành.")
    return target


def validate_candidate_csv(dataset_path: str, candidate: bytes) -> dict[str, Any]:
    """Check candidate structure against its live file without writing to disk."""
    target = catalogued_csv(dataset_path)
    if not candidate:
        raise HTTPException(status_code=422, detail="Tệp CSV đang rỗng.")
    if len(candidate) > 8 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Tệp CSV vượt giới hạn 8 MB.")
    try:
        content = candidate.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail="CSV cần được mã hóa UTF-8 hoặc UTF-8 BOM.") from exc

    try:
        reader = csv.reader(io.StringIO(content, newline=""), strict=True)
        rows = list(reader)
    except csv.Error as exc:
        raise HTTPException(status_code=422, detail=f"Cấu trúc CSV không hợp lệ: {exc}.") from exc
    if not rows:
        raise HTTPException(status_code=422, detail="CSV chưa có dòng tiêu đề.")

    current_columns, current_rows = read_csv_rows(target)
    candidate_columns = [value.strip() for value in rows[0]]
    errors: list[str] = []
    warnings: list[str] = []
    if not candidate_columns or any(not name for name in candidate_columns):
        errors.append("Tên cột không được để trống.")
    if len(candidate_columns) != len(set(candidate_columns)):
        errors.append("Tên cột bị trùng.")
    if candidate_columns != current_columns:
        errors.append("Tên hoặc thứ tự cột không khớp bộ dữ liệu đang dùng.")

    field_count = len(candidate_columns)
    valid_rows: list[list[str]] = []
    malformed_lines: list[int] = []
    blank_lines = 0
    seen: set[tuple[str, ...]] = set()
    duplicate_count = 0
    missing_by_column = {name: 0 for name in candidate_columns}
    numeric_columns: set[str] = set()
    for column in current_columns:
        nonempty = [row.get(column) for row in current_rows if row.get(column) is not None]
        if nonempty and sum(isinstance(value, (int, float)) and not isinstance(value, bool) for value in nonempty) / len(nonempty) >= 0.8:
            numeric_columns.add(column)
    invalid_numeric: dict[str, int] = {name: 0 for name in numeric_columns}

    for line_number, cells in enumerate(rows[1:], start=2):
        if not cells or all(not value.strip() for value in cells):
            blank_lines += 1
            continue
        if len(cells) != field_count:
            malformed_lines.append(line_number)
            continue
        normalized = tuple(value.strip() for value in cells)
        if normalized in seen:
            duplicate_count += 1
        else:
            seen.add(normalized)
        valid_rows.append(cells)
        for column, value in zip(candidate_columns, cells):
            value = value.strip()
            if not value:
                missing_by_column[column] = missing_by_column.get(column, 0) + 1
            elif column in numeric_columns:
                try:
                    numeric = float(value)
                    if not math.isfinite(numeric):
                        raise ValueError("non-finite")
                except ValueError:
                    invalid_numeric[column] += 1

    if malformed_lines:
        errors.append(f"{len(malformed_lines)} dòng có số trường khác tiêu đề (ví dụ dòng {', '.join(map(str, malformed_lines[:5]))}).")
    if not valid_rows:
        errors.append("CSV không có dòng dữ liệu hợp lệ.")
    if duplicate_count:
        errors.append(f"Phát hiện {duplicate_count} dòng trùng hoàn toàn.")
    for column, count in invalid_numeric.items():
        if count:
            errors.append(f"Cột số '{column}' có {count} giá trị không phải số hữu hạn.")
    if blank_lines:
        warnings.append(f"Bỏ qua {blank_lines} dòng trắng cuối/giữa tệp.")
    missing_total = sum(missing_by_column.values())
    if missing_total:
        warnings.append(f"Có {missing_total} ô trống; cần đối chiếu với trạng thái công bố của nguồn.")

    return {
        "ok": not errors,
        "dataset_path": dataset_path,
        "dataset_title": dataset_description(target.name, target)["title"],
        "current_rows": len(current_rows),
        "candidate_rows": len(valid_rows),
        "columns_match": candidate_columns == current_columns,
        "columns": candidate_columns,
        "missing_cells": missing_total,
        "missing_by_column": {key: value for key, value in missing_by_column.items() if value},
        "duplicate_rows": duplicate_count,
        "errors": errors,
        "warnings": warnings,
        "preview": [dict(zip(candidate_columns, row)) for row in valid_rows[:8]],
        "candidate_sha256": hashlib.sha256(candidate).hexdigest(),
        "candidate_bytes": len(candidate),
    }


def version_history(limit: int = 12) -> list[dict[str, Any]]:
    history: list[dict[str, Any]] = []
    for path in (ROOT / "data_versions").glob("gdp-*.json"):
        if not path.name.endswith(".json") or not VERSION_ID_PATTERN.fullmatch(path.stem):
            continue
        manifest = read_manifest(path)
        version_id = manifest.get("version_id")
        if not isinstance(version_id, str) or not VERSION_ID_PATTERN.fullmatch(version_id):
            continue
        history.append({
            "version_id": version_id,
            "created_utc": manifest.get("created_utc"),
            "retrieved_at_utc": manifest.get("retrieved_at_utc"),
            "archive": f"/data_versions/{version_id}.zip",
            "file_count": len(manifest.get("files", [])),
        })
    history.sort(key=lambda item: str(item.get("created_utc") or ""), reverse=True)
    return history[:limit]


app = FastAPI(
    title="V-MEST API",
    description=(
        "API đọc dữ liệu GDP Việt Nam, các chỉ báo vĩ mô, GRDP địa phương, "
        "so sánh mô hình và kịch bản dự báo đến 2030. Số dự báo là kịch bản mô hình, không phải số liệu chính thức."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

app.mount("/assets", StaticFiles(directory=str(ROOT / "assets")), name="assets")

default_origins = [
    "https://nhian-hash.github.io",
    "http://localhost:8000",
    "http://localhost:8502",
    "http://127.0.0.1:8000",
    "http://127.0.0.1:8502",
]
configured_origins = [value.strip() for value in os.getenv("CORS_ORIGINS", "").split(",") if value.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(set(default_origins + configured_origins)),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


def _source_urls(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value.startswith(("https://", "http://")) else []
    if isinstance(value, dict):
        return [url for child in value.values() for url in _source_urls(child)]
    if isinstance(value, list):
        return [url for child in value for url in _source_urls(child)]
    return []


def _project_info_markup() -> tuple[str, str]:
    manifests: dict[str, Any] = {}
    for name, path in {
        "catalog": ROOT / "data" / "catalog.json",
        "refresh": ROOT / "refresh_manifest.json",
        "analysis": ROOT / "analysis_manifest.json",
    }.items():
        try:
            manifests[name] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            manifests[name] = {}

    files = manifests["catalog"].get("files", {})
    records = files.values() if isinstance(files, dict) else files if isinstance(files, list) else []
    file_count = len(files) if isinstance(files, (dict, list)) else 0
    sources = sorted({
        str(record.get("source")) for record in records
        if isinstance(record, dict) and record.get("source") and record.get("source") != "Phân tích hệ thống"
    })
    urls = sorted(set(_source_urls(manifests["refresh"].get("sources", {}))))
    models = manifests["analysis"].get("forecast_evaluation", {}).get("models", [])
    labels = {
        "Naive_last_value": "Naive — giữ nguyên mức GDP gần nhất",
        "Drift_mean_log_change": "Drift — ngoại suy thay đổi log trung bình",
        "Linear_log_trend": "Xu hướng tuyến tính trên log GDP",
        "GRU_logGDP": "GRU",
        "LSTM_logGDP": "LSTM",
    }
    model_items = "".join(f"<li>{html_escape(labels.get(name, str(name)))}</li>" for name in models)
    source_items = "".join(
        f'<li><a href="{html_escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{html_escape(url)}</a></li>'
        for url in urls
    ) or "<li>Chưa có URL nguồn trong manifest.</li>"
    source_text = " · ".join(html_escape(name) for name in sources) or "Chưa phân loại"

    nav = '<button type="button" class="nav-link" data-page="project-info"><span class="nav-icon">ⓘ</span>Thông tin đề tài</button>'
    section = f'''<section id="project-info" class="section page">
  <div class="section-head"><div><h2>Thông tin đề tài</h2><span class="sub">Thông tin sinh viên, hướng dẫn, dữ liệu và phương pháp nghiên cứu</span></div></div>
  <div class="grid-equal">
    <article class="panel"><div class="panel-title">Thông tin sinh viên và đề tài</div>
      <div class="status-row"><span>Họ tên</span><strong>Bùi Nhĩ Ân</strong></div>
      <div class="status-row"><span>MSSV</span><strong>2311553345</strong></div>
      <div class="status-row"><span>Giảng viên hướng dẫn</span><strong>ThS. Vương Xuân Chí</strong></div>
      <div class="panel-title" style="margin-top:14px">Tên đề tài</div>
      <p>Xây dựng hệ thống xử lý và phân tích dự báo GDP toàn diện (End-to-End) tại Việt Nam</p>
    </article>
    <article class="panel"><div class="panel-title">Quy mô dữ liệu</div><div class="data-footer">
      <div class="data-box"><b>{file_count}</b><span>Tệp dữ liệu<br>trong catalog</span></div>
      <div class="data-box"><b>{len(urls)}</b><span>Địa chỉ nguồn<br>trong manifest</span></div>
      <div class="data-box"><b>{len(sources)}</b><span>Nhóm nguồn<br>bên ngoài</span></div>
    </div><div class="footnote" style="margin-top:12px">Nguồn ngoài: {source_text}</div></article>
  </div>
  <article class="panel" style="margin-top:14px"><div class="panel-title">Thuật toán và mô hình dự báo · {len(models)} mô hình</div>
    <div class="panel-sub">Các mô hình được so sánh để dự báo GDP thực đến năm 2030</div>
    <ol class="table" style="padding-left:24px">{model_items}</ol>
    <div class="footnote">Kỹ thuật phân tích bổ sung: nội suy Cubic Spline chỉ để tương thích/hiển thị; kiểm định ADF; bộ lọc HP; tương quan Pearson và Spearman; backtest expanding-window rolling-origin. MAPE, sMAPE, MAE, RMSE và MASE là chỉ số đánh giá, không phải thuật toán.</div>
  </article>
  <details class="panel" style="margin-top:14px"><summary class="panel-title" style="cursor:pointer">Danh sách địa chỉ nguồn dữ liệu ({len(urls)} địa chỉ)</summary>
    <div class="panel-sub" style="margin:6px 0 10px">Các URL được ghi trong refresh manifest. Chọn một địa chỉ để mở nguồn gốc.</div>
    <ol style="padding-left:24px;overflow-wrap:anywhere">{source_items}</ol>
  </details>
</section>'''
    return nav, section


@app.get("/", include_in_schema=False)
@app.get("/index.html", include_in_schema=False)
def introduction() -> FileResponse:
    """Serve the standalone V-MEST introduction page."""
    page = ROOT / "index.html"
    if not page.is_file():
        raise HTTPException(status_code=404, detail="Chưa có trang giới thiệu V-MEST.")
    return FileResponse(page, media_type="text/html", headers={"Cache-Control": "no-cache"})


def _render_initial_overview_kpis(html: str) -> str:
    """Render the overview KPI snapshot in HTML so it survives a cold or failed JS boot."""
    def replace_text(document: str, element_id: str, value: str) -> str:
        pattern = rf'(<(?:div|span)\b(?=[^>]*\bid="{re.escape(element_id)}")[^>]*>).*?(</(?:div|span)>)'
        return re.sub(
            pattern,
            lambda match: match.group(1) + html_escape(value) + match.group(2),
            document,
            count=1,
            flags=re.DOTALL,
        )

    def is_number(value: Any) -> bool:
        return isinstance(value, (int, float)) and math.isfinite(value)

    def vi_number(value: float, digits: int = 2) -> str:
        formatted = f"{value:,.{digits}f}"
        return formatted.replace(",", "\0").replace(".", ",").replace("\0", ".")

    def delta_text(value: float | None, unit: str, reference: str | None = None) -> str:
        if value is None or not math.isfinite(value):
            return "Chưa đủ kỳ so sánh"
        arrow = "↑ " if value > 0 else "↓ " if value < 0 else "→ "
        sign = "+" if value > 0 else ""
        suffix = f" · {reference}" if reference else ""
        return f"{arrow}{sign}{vi_number(value)} {unit}{suffix}"

    values = {
        "nominal-kpi": "Chưa có dữ liệu",
        "nominal-change": "Chưa đủ kỳ so sánh",
        "real-kpi": "Chưa có dữ liệu",
        "real-change": "Chưa đủ kỳ so sánh",
        "q3-kpi": "Chưa có dữ liệu",
        "quarter-change": "Chưa đủ kỳ so sánh",
        "cpi-kpi": "Chưa có dữ liệu",
        "cpi-change": "Chưa đủ kỳ so sánh",
    }
    footnotes: dict[str, str] = {}
    freshness = "Chưa có dữ liệu"

    try:
        match = re.search(
            r"(?:const|let)\s+D\s*=\s*(.*?)\s*;\s*const\s+\$\s*=",
            html,
            flags=re.DOTALL,
        )
        if not match:
            raise ValueError("Dashboard snapshot not found")
        data = json.loads(match.group(1))
        latest = data.get("latest") or {}
        gdp_rows = data.get("gdp") or []
        nominal_rows = sorted(
            (row for row in gdp_rows if is_number(row.get("nominalUsdB"))),
            key=lambda row: int(row["year"]),
        )
        growth_rows = sorted(
            (row for row in gdp_rows if is_number(row.get("growth"))),
            key=lambda row: int(row["year"]),
        )
        if nominal_rows:
            nominal = nominal_rows[-1]
            values["nominal-kpi"] = f"{vi_number(nominal['nominalUsdB'])} tỷ USD"
            footnotes["nominal-foot"] = f"USD hiện hành · {nominal['year']} · World Bank WDI"
            previous = nominal_rows[-2] if len(nominal_rows) > 1 else None
            delta = (nominal["nominalUsdB"] / previous["nominalUsdB"] - 1) * 100 if previous and previous["nominalUsdB"] else None
            values["nominal-change"] = delta_text(delta, "%", f"so với năm {previous['year']}" if previous else None)
        if growth_rows:
            growth = growth_rows[-1]
            values["real-kpi"] = f"{vi_number(growth['growth'])}%"
            footnotes["real-foot"] = f"USD cố định năm 2015 · {growth['year']} · World Bank WDI"
            previous = growth_rows[-2] if len(growth_rows) > 1 else None
            delta = growth["growth"] - previous["growth"] if previous else None
            values["real-change"] = delta_text(delta, "điểm %", f"so với năm {previous['year']}" if previous else None)
        quarter_rows = sorted(
            (row for row in data.get("quarterly") or [] if is_number(row.get("growth"))),
            key=lambda row: str(row.get("period") or ""),
        )
        if quarter_rows:
            quarter = quarter_rows[-1]
            period = str(quarter.get("period") or "")
            period_match = re.fullmatch(r"(\d{4})-Q(\d)", period)
            period_label = f"Quý {period_match.group(2)}/{period_match.group(1)}" if period_match else period
            status = {
                "so_bo": "sơ bộ",
                "uoc_tinh": "ước tính",
                "chinh_thuc": "chính thức",
                "uoc_tinh_chinh_thuc": "ước tính chính thức",
            }.get(str(quarter.get("status") or ""), "ước tính chính thức")
            values["q3-kpi"] = f"{vi_number(quarter['growth'])}%"
            footnotes["quarter-foot"] = f"So với cùng kỳ · {period_label} · {status} · NSO"
            previous = quarter_rows[-2] if len(quarter_rows) > 1 else None
            delta = quarter["growth"] - previous["growth"] if previous else None
            previous_period = str(previous.get("period") or "") if previous else ""
            previous_match = re.fullmatch(r"(\d{4})-Q(\d)", previous_period)
            previous_label = f"Quý {previous_match.group(2)}/{previous_match.group(1)}" if previous_match else previous_period
            values["quarter-change"] = delta_text(delta, "điểm %", f"so với tốc độ cùng kỳ tại {previous_label}" if previous else None)
        cpi_rate = latest.get("cpiPublishedRate")
        cpi_date = str(latest.get("cpiDate") or "")
        if is_number(cpi_rate):
            values["cpi-kpi"] = f"{vi_number(cpi_rate)}%"
            cpi_months = latest.get("cpiMonthCount")
            cpi_year = cpi_date[:4] if cpi_date else ""
            cpi_status = "chính thức" if latest.get("cpiStatus") == "cong_bo_chinh_thuc_nso" else "ước tính"
            footnotes["cpi-foot"] = f"Bình quân lũy kế T1–T{cpi_months or ''} · {cpi_year} · {cpi_status} NSO"
        previous_cpi = latest.get("cpiPreviousPublishedRate")
        previous_months = latest.get("cpiPreviousMonthCount")
        cpi_delta = cpi_rate - previous_cpi if is_number(cpi_rate) and is_number(previous_cpi) else None
        cpi_reference = f"so với bình quân lũy kế {previous_months} tháng của năm {cpi_date[:4]}" if previous_months else "so với kỳ công bố trước"
        values["cpi-change"] = delta_text(cpi_delta, "điểm %", cpi_reference)

        def month_label(value: Any) -> str:
            text = str(value or "")
            month_match = re.match(r"^(\d{4})-(\d{2})", text)
            return f"{month_match.group(2)}/{month_match.group(1)}" if month_match else "chưa có"

        latest_period = quarter_rows[-1].get("period") if quarter_rows else "chưa có"
        freshness = (
            f"GDP năm {nominal_rows[-1]['year'] if nominal_rows else 'chưa có'} · "
            f"Tăng trưởng quý {latest_period} · CPI công bố {month_label(cpi_date)} · "
            f"Tỷ giá {month_label(latest.get('fxDate'))}"
        )
    except (KeyError, TypeError, ValueError, json.JSONDecodeError, OverflowError):
        # Never leave the initial loading copy in place if a snapshot is damaged.
        pass

    for element_id, value in values.items():
        html = replace_text(html, element_id, value)
    for element_id, value in footnotes.items():
        html = replace_text(html, element_id, value)
    return replace_text(html, "overview-freshness", freshness)

@app.get("/dashboard", include_in_schema=False)
@app.get("/dashboard.html", include_in_schema=False)
def dashboard() -> Response:
    """Serve the dashboard while retaining direct file and route access."""
    page = ROOT / "dashboard.html"
    if not page.is_file():
        raise HTTPException(status_code=404, detail="Chưa có tệp dashboard.html.")

    html = page.read_text(encoding="utf-8")
    html = _render_initial_overview_kpis(html)
    html = re.sub(r'<span id="version-pill" class="pill">.*?</span>', "", html, count=1)
    html = html.replace("$('version-pill').textContent=`Version ${D.version.id}`;", "")
    # Add strokes to the existing canvas marks; values and chart calculations stay untouched.
    if "<!-- vmest-chart-outline-v1 -->" not in html:
        chart_html = html
        chart_html, line_strokes = re.subn(
            r"c\.strokeStyle=s\.color;c\.lineWidth=s\.lineWidth\|\|2\.4;c\.setLineDash\(s\.dash\|\|\[\]\);c\.stroke\(\);c\.setLineDash\(\[\]\);if\(!s\.noPoints\)",
            "c.lineJoin='round';c.lineCap='round';c.setLineDash(s.dash||[]);c.strokeStyle=css('--surface');c.lineWidth=(s.lineWidth||2.4)+3.2;c.stroke();c.strokeStyle=s.color;c.lineWidth=s.lineWidth||2.4;c.stroke();c.setLineDash([]);if(!s.noPoints)",
            chart_html,
            count=1,
        )
        chart_html, point_strokes = re.subn(
            r"c\.arc\(x\(i\),y\(v\),2\.5,0,Math\.PI\*2\);c\.fillStyle=s\.color;c\.fill\(\)",
            "c.arc(x(i),y(v),3.2,0,Math.PI*2);c.fillStyle=s.color;c.fill();c.strokeStyle=css('--surface');c.lineWidth=1.4;c.stroke()",
            chart_html,
            count=1,
        )
        chart_html, bar_strokes = re.subn(
            r"c\.fillRect\(xx,yy,bw,Math\.max\(1,base-yy\)\)",
            "const barHeight=Math.max(1,base-yy);c.fillRect(xx,yy,bw,barHeight);c.save();c.globalAlpha=.55;c.strokeStyle=css('--text');c.lineWidth=1;c.strokeRect(xx+.5,yy+.5,Math.max(0,bw-1),Math.max(0,barHeight-1));c.restore()",
            chart_html,
            count=1,
        )
        if line_strokes == 1 and point_strokes == 1 and bar_strokes == 1:
            html = chart_html.replace("</head>", "<!-- vmest-chart-outline-v1 -->\n</head>", 1)
    html = html.replace(
        "Mở Training Lab để tải kết quả đã tiền tính.",
        "Kết quả kiểm định sẽ tự tải khi mục này xuất hiện trên màn hình.",
    )
    html = re.sub(
        r'<footer id="page-footer"[^>]*>.*?</footer>',
        '<footer id="page-footer" class="footnote page-footer" style="display:none"></footer>',
        html,
        count=1,
        flags=re.DOTALL,
    )
    # Keep the brand image as a cached static asset instead of a large base64 blob.
    # Match only valid base64 characters so a malformed/truncated attribute can
    # never consume the rest of the dashboard HTML.
    html = re.sub(
        r'(<img\s+src=")data:image/png;base64,[A-Za-z0-9+/=\r\n]+(")',
        r'\1/assets/v-mest-logo.svg\2',
        html,
        count=1,
    )
    # Version the logo URL so browsers load animation updates instead of stale cache.
    html = html.replace(
        'src="/assets/v-mest-logo.svg"',
        'src="/assets/v-mest-logo.svg?v=vmest-source-exact-20261123"',
        1,
    )
    # Use the same original logo for the browser tab icon.
    html = html.replace(
        'href="assets/v-mest-logo.png"',
        'href="/assets/v-mest-logo.svg?v=vmest-source-exact-20261123"',
        1,
    )
    # On narrow screens, keep navigation anchored to the left in a slide-out
    # drawer instead of converting every page link into a horizontal top bar.
    if 'id="mobile-nav-toggle"' not in html:
        html = html.replace(
            '<header class="topbar">',
            '<header class="topbar"><button id="mobile-nav-toggle" class="mobile-nav-toggle" type="button" aria-label="Mở điều hướng bên trái" aria-expanded="false">☰</button>',
            1,
        )
    if 'id="nav-backdrop"' not in html:
        html = html.replace(
            "</aside>",
            '</aside><button id="nav-backdrop" class="nav-backdrop" type="button" aria-label="Đóng điều hướng"></button>',
            1,
        )
    if 'id="vmest-left-nav-responsive"' not in html:
        mobile_nav_css = '''<style id="vmest-left-nav-responsive">
.mobile-nav-toggle{display:none;border:1px solid var(--line,#dbe3ee);background:var(--surface,#fff);border-radius:9px;width:38px;height:38px;align-items:center;justify-content:center;cursor:pointer;font-size:18px;flex:0 0 auto}.nav-backdrop{display:none}
@media(max-width:740px){.app{display:block!important}.sidebar{position:fixed!important;top:0!important;bottom:0!important;left:0!important;width:min(260px,82vw)!important;height:100vh!important;height:100dvh!important;min-height:0!important;z-index:7!important;overflow-y:auto!important;transform:translateX(-105%);transition:transform .2s ease;box-shadow:var(--shadow,0 12px 32px rgba(20,35,60,.18));border-right:1px solid var(--line,#dbe3ee)!important;border-bottom:0!important;padding:18px 14px!important}.dark .sidebar{border-right-color:#3a374e!important}body.nav-open .sidebar{transform:translateX(0)}body.nav-open .nav-backdrop{display:block;position:fixed;inset:0;z-index:6;border:0;background:rgba(15,23,42,.42)}.mobile-nav-toggle{display:inline-flex!important}.nav-label{display:block!important}.nav{display:flex!important;flex-direction:column!important;align-items:stretch;overflow:visible!important;gap:0!important;padding:0!important}.nav .nav-link{display:flex!important;width:100%!important;flex:0 0 auto!important;white-space:normal!important;text-align:left!important;margin:3px 0!important;padding:10px 11px!important}.side-bottom{display:block!important}.topbar{height:auto;min-height:80px;padding:14px 15px;gap:8px 10px;flex-wrap:wrap;align-items:center}.topbar-leading{flex:1 1 calc(100% - 48px);min-width:0}.topbar-title-group{min-width:0;flex:1 1 0}.topbar-title-group .top-title{max-width:100%;white-space:normal;font-size:25px}.top-sub{display:block;font-size:13.5px}.top-actions{flex:1 1 100%;max-width:100%;justify-content:flex-end}.top-actions .pill:first-child{display:none}.content{padding:17px 14px 35px}.welcome{align-items:start;flex-direction:column}.welcome-note{width:100%}.kpis{gap:9px}.kpi{padding:12px;min-height:105px}.kpi-value{font-size:21px}.grid-equal{grid-template-columns:1fr}.model-layout{grid-template-columns:1fr}.data-footer{grid-template-columns:1fr}.region-row{grid-template-columns:minmax(115px,1fr) 1.5fr 45px}}
</style>'''
        html = html.replace("</head>", mobile_nav_css + "\n</head>", 1)
    if 'id="vmest-left-nav-behavior"' not in html:
        mobile_nav_js = '''<script id="vmest-left-nav-behavior">(() => {const toggle=document.getElementById("mobile-nav-toggle"),backdrop=document.getElementById("nav-backdrop");if(!toggle||!backdrop)return;const setOpen=open=>{document.body.classList.toggle("nav-open",open);toggle.setAttribute("aria-expanded",String(open));};toggle.addEventListener("click",()=>setOpen(!document.body.classList.contains("nav-open")));backdrop.addEventListener("click",()=>setOpen(false));document.querySelectorAll(".nav-link").forEach(link=>link.addEventListener("click",()=>setOpen(false)));})();</script>'''
        html = html.replace("</body>", mobile_nav_js + "\n</body>", 1)
    # Keep historical-cutoff evaluation inside Training Lab, not as another
    # top-level page. This also migrates a previously generated standalone page.
    html = re.sub(
        r"\s*<button\b[^>]*data-page=[\"']model-arena[\"'][^>]*>.*?</button>\s*",
        "\n      ",
        html,
        count=1,
        flags=re.DOTALL,
    )
    models_marker = '<section id="models" class="section page">'
    models_start = html.find(models_marker)
    models_end = html.find("</section>", models_start) if models_start >= 0 else -1
    arena_start = html.find('id="model-arena"')
    arena_inside_models = models_start >= 0 and models_end >= 0 and models_start < arena_start < models_end
    if not arena_inside_models:
        fragment_path = ROOT / "templates" / "backtest_arena.html"
        arena_fragment = fragment_path.read_text(encoding="utf-8") if fragment_path.is_file() else ""
        old_page = re.search(
            r'<section id="model-arena" class="section page">(.*?)</section>',
            html,
            flags=re.DOTALL,
        )
        if old_page:
            html = html[:old_page.start()] + html[old_page.end():]
            models_start = html.find(models_marker)
            models_end = html.find("</section>", models_start) if models_start >= 0 else -1
        if arena_fragment and models_end >= 0:
            html = html[:models_end] + "\n        " + arena_fragment + "\n      " + html[models_end:]
    if "assets/backtest-arena.css" not in html:
        html = html.replace("</head>", '<link rel="stylesheet" href="/assets/backtest-arena.css">\n</head>', 1)
    html = html.replace("vmest-ui-system.css?v=20261201-1", "vmest-ui-system.css?v=20261201-3")
    html = html.replace("backtest-arena.js?v=20261126-1", "backtest-arena.js?v=20261126-2")
    html = html.replace('src="assets/backtest-arena.js"', 'src="assets/backtest-arena.js?v=20261126-2"')
    html = html.replace('src="/assets/backtest-arena.js"', 'src="/assets/backtest-arena.js?v=20261126-2"')
    if "assets/backtest-arena.js" not in html:
        html = html.replace("</body>", '<script src="/assets/backtest-arena.js?v=20261126-2" defer></script>\n</body>', 1)
    for old_version in (
        "20261127-2",
        "20261127-3",
        "20261127-4",
        "20261127-5",
        "20261130-4",
        "20261130-5",
        "20261130-6",
        "20261130-7",
        "20261130-8",
        "20261130-9",
        "20261130-10",
    ):
        html = html.replace(f"vmest-motion.css?v={old_version}", "vmest-motion.css?v=20261201-1")
    html = html.replace("vmest-motion.css?v=20261201-1", "vmest-motion.css?v=20261204-topbar-1")
    html = html.replace('href="assets/vmest-motion.css"', 'href="assets/vmest-motion.css?v=20261204-topbar-1"')
    html = html.replace('href="/assets/vmest-motion.css"', 'href="/assets/vmest-motion.css?v=20261204-topbar-1"')
    if "assets/vmest-motion.css" not in html:
        html = html.replace("</head>", '<link rel="stylesheet" href="/assets/vmest-motion.css?v=20261204-topbar-1">\n</head>', 1)
    for old_version in ("20261126-2", "20261126-3", "20261126-4", "20261126-5", "20261126-6", "20261127-1", "20261127-2", "20261127-3", "20261127-4", "20261130-4", "20261130-5", "20261130-6", "20261130-7", "20261130-8", "20261130-9", "20261130-10"):
        html = html.replace(f"vmest-motion.js?v={old_version}", "vmest-motion.js?v=20261201-1")
    html = html.replace('src="assets/vmest-motion.js"', 'src="assets/vmest-motion.js?v=20261201-1"')
    html = html.replace('src="/assets/vmest-motion.js"', 'src="/assets/vmest-motion.js?v=20261201-1"')
    if "assets/vmest-motion.js" not in html:
        html = html.replace("</body>", '<script src="/assets/vmest-motion.js?v=20261201-1" defer></script>\n</body>', 1)
    for old_version in ("20261126-2", "20261126-3", "20261126-4", "20261126-5", "20261126-6", "20261127-1", "20261127-2", "20261127-3", "20261127-4", "20261130-4", "20261130-5", "20261130-6", "20261130-7", "20261130-8", "20261130-9", "20261130-10"):
        html = html.replace(f"chart-depth.js?v={old_version}", "chart-depth.js?v=20261130-11")
    html = html.replace('src="assets/chart-depth.js"', 'src="assets/chart-depth.js?v=20261130-11"')
    html = html.replace('src="/assets/chart-depth.js"', 'src="/assets/chart-depth.js?v=20261130-11"')
    if "assets/chart-depth.js" not in html:
        html = html.replace("</body>", '<script src="/assets/chart-depth.js?v=20261130-11" defer></script>\n</body>', 1)
    for old_version in ("20261126-2", "20261126-3", "20261126-4", "20261126-5", "20261126-6", "20261127-1", "20261127-2", "20261127-3", "20261127-4", "20261130-4", "20261130-5", "20261130-6", "20261130-7", "20261130-8", "20261130-9"):
        html = html.replace(f"chart-interactions.js?v={old_version}", "chart-interactions.js?v=20261130-10")
    html = html.replace('src="assets/chart-interactions.js"', 'src="assets/chart-interactions.js?v=20261130-10"')
    html = html.replace('src="/assets/chart-interactions.js"', 'src="/assets/chart-interactions.js?v=20261130-10"')
    if "assets/chart-interactions.js" not in html:
        html = html.replace("</body>", '<script src="/assets/chart-interactions.js?v=20261130-10" defer></script>\n</body>', 1)
    html = re.sub(
        r'((?:src|href)="[^"]*vmest-live\.js\?v=)[^"]+(")',
        r'\g<1>20261203-11\2',
        html,
    )
    if "assets/vmest-live.js" not in html:
        html = html.replace("</body>", '<script src="/assets/vmest-live.js?v=20261203-11" defer></script>\n</body>', 1)
    if 'id="project-info"' not in html:
        nav_item, info_section = _project_info_markup()
        html = html.replace("</nav>", nav_item + "</nav>", 1)
        footer_marker = '<footer id="page-footer"'
        if footer_marker in html:
            html = html.replace(footer_marker, info_section + "\n      " + footer_marker, 1)
        else:
            html = html.replace("</main>", info_section + "</main>", 1)
        meta_key = "'data-status':['Quản lý dữ liệu','Danh mục cấu trúc, nguồn và chất lượng dữ liệu']"
        info_meta = "'project-info':['Thông tin đề tài','Sinh viên · giảng viên hướng dẫn · dữ liệu · thuật toán']"
        if meta_key in html:
            html = html.replace(meta_key, meta_key + "," + info_meta, 1)
        else:
            html = html.replace("}[page];$('top-title')", "," + info_meta + "}[page];$('top-title')", 1)
    export_script = r"""<script>
(() => {
  const endpoint = '/api/v1/exports';
  const csvCell = value => `"${String(value ?? '').replaceAll('"', '""')}"`;
  function submitExport(fileName, contentType, content) {
    const form = document.createElement('form');
    form.method = 'POST';
    form.action = endpoint;
    form.enctype = 'application/x-www-form-urlencoded';
    form.acceptCharset = 'UTF-8';
    form.style.display = 'none';
    for (const [name, value] of Object.entries({file_name: fileName, content_type: contentType, content})) {
      const field = document.createElement('textarea');
      field.name = name;
      field.value = value;
      form.appendChild(field);
    }
    document.body.appendChild(form);
    form.submit();
    window.setTimeout(() => form.remove(), 1000);
  }
  window.downloadCsv = (fileName, headers, rows) => {
    const csv = '\ufeff' + [headers.map(csvCell).join(','), ...rows.map(row => headers.map(key => csvCell(row[key])).join(','))].join('\r\n');
    submitExport(fileName, 'text/csv; charset=utf-8', csv);
  };
  window.downloadJson = (fileName, value) => submitExport(fileName, 'application/json; charset=utf-8', JSON.stringify(value, null, 2));
})();
</script>"""
    release_markup = r'''<style>
.vmest-release-center{margin-top:14px}.vmest-release-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.vmest-release-box{border:1px solid var(--line,#dbe3ee);border-radius:12px;padding:14px;background:var(--surface,#fff);min-width:0}.vmest-release-controls{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:12px 0}.vmest-release-controls select,.vmest-release-controls input{max-width:100%;min-height:42px}.vmest-release-status{font-weight:700}.vmest-release-report{margin-top:12px}.vmest-release-table{max-height:300px;overflow:auto}.vmest-release-note{line-height:1.6}.vmest-release-box .panel-title{margin-bottom:6px}@media(max-width:760px){.vmest-release-grid{grid-template-columns:1fr}.vmest-release-controls>*{width:100%}}
</style>
<article class="panel vmest-release-center" id="release-center">
  <div class="section-head"><div><div class="panel-title">Trung tâm vận hành dữ liệu</div><div class="panel-sub">Theo dõi phiên bản đang chạy, kiểm tra CSV cập nhật và chuẩn bị gói thay đổi</div></div><span id="ops-live-status" class="status-tag" role="status" aria-live="polite">Đang kết nối…</span><button id="ops-retry" class="select export-btn" type="button" style="display:none">Thử lại</button></div>
  <div class="vmest-release-grid">
    <div class="vmest-release-box"><div class="panel-title">Bản dữ liệu công khai</div><div class="status-row"><span>Phiên bản đang chạy</span><strong id="ops-current-version">—</strong></div><div class="status-row"><span>Số bộ dữ liệu</span><strong id="ops-dataset-count">—</strong></div><div class="status-row"><span>Cập nhật nguồn gần nhất</span><strong id="ops-source-date">—</strong></div><div class="vmest-release-controls"><a id="ops-current-snapshot" class="select export-btn" href="#" download>Tải snapshot hiện hành</a></div></div>
    <div class="vmest-release-box"><div class="panel-title">Kiểm tra dữ liệu ứng viên</div><div class="panel-sub">Chọn CSV hiện có để thay thế, tải tệp mới và đối chiếu cấu trúc/giá trị trước khi đưa vào repo.</div><div class="vmest-release-controls"><select id="ops-dataset-target" class="select" aria-label="Bộ dữ liệu cần cập nhật"></select><input id="ops-candidate-file" type="file" accept=".csv,text/csv" aria-label="Chọn tệp CSV ứng viên"></div><div class="vmest-release-controls"><button id="ops-validate" class="select export-btn" type="button">Kiểm tra và xem trước</button><button id="ops-package" class="select export-btn" type="button" disabled>Tải gói đề xuất</button></div><div id="ops-release-report" class="vmest-release-report" aria-live="polite"></div></div>
  </div>
  <div class="footnote vmest-release-note" style="margin-top:12px">Các chức năng xem, lọc, tải dữ liệu và đổi giao diện vẫn mở cho mọi người. Kiểm tra và đóng gói ứng viên không ghi đè dữ liệu công khai. Để phát hành/khôi phục thật, chủ repo cập nhật hoặc khôi phục tệp trong GitHub; Render tự triển khai theo phiên bản đã duyệt. Tệp CSV được kiểm tra tạm thời trong bộ nhớ, không lưu lên máy chủ.</div>
  <div class="vmest-release-grid" style="margin-top:12px"><div class="vmest-release-box"><div class="panel-title">Lịch sử snapshot</div><div class="panel-sub">Tải một bản chụp dữ liệu trước đó để đối chiếu hoặc phục hồi qua repo.</div><div class="vmest-release-controls"><select id="ops-history-version" class="select" aria-label="Chọn snapshot dữ liệu"></select><a id="ops-history-download" class="select export-btn" href="#" download>Tải snapshot đã chọn</a></div></div><div class="vmest-release-box"><div class="panel-title">Quy trình phát hành</div><ol class="vmest-release-note" style="padding-left:22px;margin:6px 0"><li>Kiểm tra schema, dòng trùng, ô trống và giá trị số.</li><li>Tải gói đề xuất gồm CSV cùng manifest kiểm tra.</li><li>Đưa tệp vào đúng đường dẫn trong repo, xem lại diff rồi commit.</li><li>Render tự deploy từ GitHub; bản mới xuất hiện sau khi deploy thành công.</li></ol></div></div>
</article>'''
    if 'id="release-center"' not in html:
        html = re.subn(
            r'(<section id="data-status"[^>]*>)',
            lambda match: match.group(1) + release_markup,
            html,
            count=1,
        )[0]
    operations_script = r"""<script>
(() => {
  const api = '/api/v1/operations';
  const el = id => document.getElementById(id);
  const show = (node, value) => { if (node) node.textContent = value ?? ''; };
  let candidateReport = null;
  async function jsonRequest(url, options = {}, timeoutMs = 0) {
    const controller = timeoutMs ? new AbortController() : null;
    const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
    try {
      const response = await fetch(url, {
        ...options,
        ...(controller ? { signal: controller.signal } : {}),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(payload.detail || `Lỗi máy chủ (${response.status})`);
      return payload;
    } catch (error) {
      if (controller?.signal.aborted) throw new Error("Hết thời gian chờ kết nối API.");
      throw error;
    } finally {
      if (timer) clearTimeout(timer);
    }
  }
  function renderPreview(report) {
    const root = el('ops-release-report');
    root.replaceChildren();
    const summary = document.createElement('div');
    summary.className = report.ok ? 'status-tag' : 'status-tag warn';
    summary.textContent = report.ok ? `Đạt kiểm tra cấu trúc · ${Number(report.candidate_rows).toLocaleString('vi-VN')} dòng · ${Number(report.columns.length).toLocaleString('vi-VN')} cột` : `Chưa đạt · ${report.errors.length} lỗi cần xử lý`;
    root.appendChild(summary);
    const metrics = document.createElement('p');
    metrics.className = 'panel-sub';
    metrics.textContent = `Dữ liệu hiện hành: ${Number(report.current_rows).toLocaleString('vi-VN')} dòng · Ứng viên: ${Number(report.candidate_rows).toLocaleString('vi-VN')} dòng · Ô trống: ${Number(report.missing_cells).toLocaleString('vi-VN')} · Trùng hoàn toàn: ${Number(report.duplicate_rows).toLocaleString('vi-VN')}`;
    root.appendChild(metrics);
    for (const message of [...report.errors, ...report.warnings]) {
      const line = document.createElement('p'); line.className = 'footnote'; line.textContent = `${report.errors.includes(message) ? 'Lỗi: ' : 'Lưu ý: '}${message}`; root.appendChild(line);
    }
    if (report.preview?.length) {
      const wrap = document.createElement('div'); wrap.className = 'table-wrap vmest-release-table';
      const table = document.createElement('table'); table.className = 'table';
      const head = document.createElement('thead'), headRow = document.createElement('tr');
      for (const key of report.columns) { const th = document.createElement('th'); th.textContent = key; headRow.appendChild(th); }
      head.appendChild(headRow); table.appendChild(head);
      const body = document.createElement('tbody');
      for (const row of report.preview) { const tr = document.createElement('tr'); for (const key of report.columns) { const td = document.createElement('td'); td.textContent = row[key] ?? ''; tr.appendChild(td); } body.appendChild(tr); }
      table.appendChild(body); wrap.appendChild(table); root.appendChild(wrap);
    }
  }
  let initRunning = false;
  let retryTimer = null;
  let slowTimer = null;
  let retryDelayMs = 5000;
  async function init() {
    if (initRunning) return;
    initRunning = true;
    clearTimeout(retryTimer);
    const retryButton = el('ops-retry');
    if (retryButton) {
      retryButton.disabled = true;
      retryButton.style.display = 'none';
    }
    show(el('ops-live-status'), 'Đang kết nối API…');
    slowTimer = setTimeout(() => {
      if (initRunning) show(el('ops-live-status'), 'Máy chủ đang khởi động, vui lòng chờ…');
    }, 5000);
    try {
      const [status, datasets, versions] = await Promise.all([
        jsonRequest(`${api}/status`, {}, 60000),
        jsonRequest(`${api}/datasets`, {}, 60000),
        jsonRequest(`${api}/versions`, {}, 60000)
      ]);
      show(el('ops-live-status'), 'Đang hoạt động');
      if (retryButton) retryButton.style.display = 'none';
      retryDelayMs = 5000;
      show(el('ops-current-version'), status.version_id || 'Chưa có dữ liệu');
      show(el('ops-dataset-count'), Number(status.dataset_count || 0).toLocaleString('vi-VN'));
      show(el('ops-source-date'), status.retrieved_at_utc || 'Chưa ghi nhận');
      el('ops-current-snapshot').href = status.archive_url || '#';
      const target = el('ops-dataset-target');
      target.replaceChildren();
      for (const item of datasets.datasets || []) target.add(new Option(`${item.title} · ${item.path}`, item.path));
      const history = el('ops-history-version'); history.replaceChildren();
      for (const item of versions.versions || []) history.add(new Option(`${item.version_id} · ${item.created_utc || 'không rõ ngày'}`, item.archive_url || item.archive || ''));
      const setArchive = () => { el('ops-history-download').href = history.value || '#'; };
      history.addEventListener('change', setArchive); setArchive();
    } catch (error) {
      const message = error.message || 'Không rõ lỗi kết nối.';
      show(el('ops-live-status'), `Không kết nối được API: ${message}`);
      if (retryButton) {
        retryButton.disabled = false;
        retryButton.style.display = 'inline-flex';
      }
      retryTimer = setTimeout(init, retryDelayMs);
      retryDelayMs = Math.min(retryDelayMs * 2, 30000);
    } finally {
      clearTimeout(slowTimer);
      initRunning = false;
    }
  }
  el('ops-retry')?.addEventListener('click', init);
  el('ops-candidate-file')?.addEventListener('change', () => { candidateReport = null; el('ops-package').disabled = true; el('ops-release-report').replaceChildren(); });
  el('ops-validate')?.addEventListener('click', async () => {
    const file = el('ops-candidate-file').files?.[0], datasetPath = el('ops-dataset-target').value;
    if (!file) { show(el('ops-release-report'), 'Hãy chọn tệp CSV để kiểm tra.'); return; }
    if (file.size > 8 * 1024 * 1024) { show(el('ops-release-report'), 'Tệp vượt giới hạn 8 MB.'); return; }
    const button = el('ops-validate'); button.disabled = true; button.textContent = 'Đang kiểm tra…';
    try {
      candidateReport = await jsonRequest(`${api}/validate?dataset_path=${encodeURIComponent(datasetPath)}`, {method:'POST',headers:{'Content-Type':'text/csv'},body:file});
      renderPreview(candidateReport); el('ops-package').disabled = !candidateReport.ok;
    } catch (error) { candidateReport = null; el('ops-package').disabled = true; show(el('ops-release-report'), error.message); }
    finally { button.disabled = false; button.textContent = 'Kiểm tra và xem trước'; }
  });
  el('ops-package')?.addEventListener('click', async () => {
    const file = el('ops-candidate-file').files?.[0], datasetPath = el('ops-dataset-target').value;
    if (!file || !candidateReport?.ok) return;
    const button = el('ops-package'); button.disabled = true; button.textContent = 'Đang tạo gói…';
    try {
      const response = await fetch(`${api}/package?dataset_path=${encodeURIComponent(datasetPath)}`, {method:'POST',headers:{'Content-Type':'text/csv'},body:file});
      if (!response.ok) { const body = await response.json().catch(() => ({})); throw new Error(body.detail || `Lỗi máy chủ (${response.status})`); }
      const blob = await response.blob(), url = URL.createObjectURL(blob), link = document.createElement('a');
      link.href = url; link.download = `de_xuat_${file.name.replace(/[^A-Za-z0-9_.-]/g,'_').replace(/\.csv$/i,'')}.zip`; document.body.appendChild(link); link.click(); link.remove(); URL.revokeObjectURL(url);
    } catch (error) { show(el('ops-release-report'), error.message); }
    finally { button.disabled = false; button.textContent = 'Tải gói đề xuất'; }
  });
  init();
})();
</script>"""
    insight_ui_script = r'''<script id="vmest-automated-insights">
(() => {
  const pages = {overview:'overview',macro:'gdp-real-structure','macro-compare':'macro','growth-drivers':'growth-drivers','sector-agriculture':'agriculture','sector-industry':'industry','sector-services':'services',trade:'trade','retail-fdi':'retail-fdi',regional:'regional',models:'models'};
  const state = new WeakMap();
  let activeInsightPage=null;
  function mount(id) {
    const page=document.getElementById(id), heading=page&&page.querySelector('h1,h2');
    if(!page||!heading) return;
    const anchor=heading.closest('.section-head')||heading.closest('.welcome')||heading;
    let summary=page.querySelector('.vmest-page-summary');
    if(!summary){
      summary=document.createElement('section');
      summary.className='vmest-page-summary';
      summary.setAttribute('aria-label','Tiêu đề và nhận định của trang');
      anchor.insertAdjacentElement('beforebegin',summary);
      summary.appendChild(anchor);
    }else if(anchor.parentNode!==summary){summary.appendChild(anchor)}
    let card=summary.querySelector('.vmest-insight-card');
    if(card){
      const existingContent=card.querySelector('.vmest-insight-content');
      if(existingContent&&!state.has(page))state.set(page,{content:existingContent,loading:false,loaded:false});
      return;
    }
    const header=document.createElement('div'), icon=document.createElement('span'), title=document.createElement('h3'), content=document.createElement('div');
    card=document.createElement('section');
    card.className='vmest-insight-card vmest-page-insight-card';
    card.setAttribute('aria-labelledby','vmest-insight-title-'+id);
    header.className='vmest-insight-heading';
    icon.className='vmest-insight-icon'; icon.textContent='✦'; icon.setAttribute('aria-hidden','true');
    title.className='vmest-insight-title'; title.id='vmest-insight-title-'+id; title.textContent='Nhận định nhanh';
    content.className='vmest-insight-content'; content.setAttribute('aria-live','polite'); content.setAttribute('aria-busy','false');
    header.append(icon,title); card.append(header,content); summary.appendChild(card);
    state.set(page,{content,loading:false,loaded:false});
  }
  function status(content,text,error){
    content.replaceChildren();
    const p=document.createElement('p'); p.className='vmest-insight-status'+(error?' vmest-insight-error':''); p.textContent=text; content.appendChild(p);
  }
  function appendStatements(content,statements){
    const list=document.createElement('ul');
    statements.forEach((value,index)=>{
      const text=String(value), item=document.createElement('li');
      item.style.setProperty('--vmest-insight-delay',Math.min(index,4)*55+'ms');
      const numberPattern=/[+-]?\d+(?:[.,]\d+)*/g;
      let cursor=0, match;
      while((match=numberPattern.exec(text))!==null){
        if(match.index>cursor)item.appendChild(document.createTextNode(text.slice(cursor,match.index)));
        const strong=document.createElement('strong'); strong.textContent=match[0]; item.appendChild(strong);
        cursor=numberPattern.lastIndex;
      }
      if(cursor<text.length)item.appendChild(document.createTextNode(text.slice(cursor)));
      if(!text.length)item.appendChild(document.createTextNode(''));
      list.appendChild(item);
    });
    content.appendChild(list);
  }
  function appendSources(content,files){
    if(!Array.isArray(files)||!files.length)return;
    const source=document.createElement('p'); source.className='vmest-insight-source';
    const label=document.createElement('strong'); label.textContent='Tệp dữ liệu tham chiếu: ';
    source.appendChild(label); source.appendChild(document.createTextNode(files.map(String).join(', ')));
    content.appendChild(source);
  }
  function animateCard(page){
    const card=page&&page.querySelector('.vmest-insight-card');
    if(!card||typeof card.animate!=='function'||(window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches))return;
    const motion=[{opacity:0,transform:'translateY(7px)',filter:'blur(2px)'},{opacity:1,transform:'translateY(0)',filter:'blur(0)'}];
    const options={duration:300,easing:'cubic-bezier(.22,1,.36,1)',fill:'both'};
    const heading=card.querySelector('.vmest-insight-heading'); if(heading)heading.animate(motion,options);
    card.querySelectorAll('.vmest-insight-content li').forEach((item,index)=>item.animate(motion,{...options,delay:Math.min(index,4)*55}));
  }
  async function load(id,force){
    const page=document.getElementById(id), api=pages[id]; if(!page||!api)return; mount(id);
    const entry=state.get(page); if(!entry||entry.loading||(entry.loaded&&!force))return;
    entry.loading=true; entry.content.setAttribute('aria-busy','true'); status(entry.content,'Đang tải nhận định…',false);
    const controller=new AbortController(), slow=setTimeout(()=>{if(entry.loading)status(entry.content,'Máy chủ đang khởi động, vui lòng chờ…',false);},5000), timeout=setTimeout(()=>controller.abort(),30000);
    try{
      const response=await fetch('/api/v1/insights/'+encodeURIComponent(api),{cache:'no-store',signal:controller.signal});
      if(!response.ok)throw new Error('Máy chủ trả về lỗi '+response.status+'.');
      const payload=await response.json(); entry.content.replaceChildren();
      if(payload.insight_status!=='ready'||!Array.isArray(payload.statements)||!payload.statements.length){status(entry.content,'Chưa đủ dữ liệu để tạo nhận định cho mục này.',false);}
      else{appendStatements(entry.content,payload.statements);appendSources(entry.content,payload.source_files);}
      entry.loaded=true;
    }catch(error){
      status(entry.content,error&&error.name==='AbortError'?'Yêu cầu nhận định quá thời gian chờ.':'Không tải được nhận định. '+String(error&&error.message||'Lỗi kết nối.'),true);
      const button=document.createElement('button');button.type='button';button.className='vmest-insight-retry';button.textContent='Thử lại';button.addEventListener('click',()=>load(id,true));entry.content.appendChild(button);
    }finally{clearTimeout(slow);clearTimeout(timeout);entry.loading=false;entry.content.setAttribute('aria-busy','false');if(window.VmestAutomatedInsightEngine&&typeof window.VmestAutomatedInsightEngine.renderPage==='function')window.VmestAutomatedInsightEngine.renderPage(id);}
  }
  function loadActive(){
    let active=null;
    for(const id of Object.keys(pages)){
      const page=document.getElementById(id);
      if(page&&getComputedStyle(page).display!=='none'&&page.getBoundingClientRect().height>0){if(active===null)active=id;load(id,false);}
    }
    if(active&&active!==activeInsightPage){activeInsightPage=active;animateCard(document.getElementById(active));}
  }
  document.addEventListener('click',event=>{const link=event.target&&event.target.closest?event.target.closest('[data-page]'):null;const id=link&&link.getAttribute('data-page');if(id&&pages[id])setTimeout(()=>load(id,false),80);},true);
  new MutationObserver(loadActive).observe(document.body,{subtree:true,attributes:true,attributeFilter:['class','style']});
  setTimeout(loadActive,0);
})();
</script>'''
    all_scripts = export_script + operations_script + insight_ui_script + '<script src="/assets/vmest-insight-engine.js?v=20261201-6"></script>'
    html, inserted = re.subn(r"</body\s*>", lambda match: all_scripts + match.group(0), html, count=1, flags=re.IGNORECASE)
    if not inserted:
        html += export_script
    return Response(
        content=html,
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/data_versions/{archive_name}", include_in_schema=False)
def download_version_archive(archive_name: str) -> FileResponse:
    """Serve snapshot ZIPs referenced by the public data version manifest."""
    if not archive_name.endswith(".zip") or not VERSION_ID_PATTERN.fullmatch(Path(archive_name).stem):
        raise HTTPException(status_code=404, detail="Không tìm thấy bản snapshot.")
    archive = ROOT / "data_versions" / archive_name
    if not archive.is_file() or archive.resolve().parent != (ROOT / "data_versions").resolve():
        raise HTTPException(status_code=404, detail="Không tìm thấy bản snapshot.")
    return FileResponse(
        archive,
        media_type="application/zip",
        filename=archive_name,
        headers={"Cache-Control": "public, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


@app.post(f"{API_PREFIX}/exports", tags=["Tải dữ liệu"])
async def export_download(request: Request) -> Response:
    """Return dashboard-generated CSV/JSON as an HTTP attachment for mobile browsers."""
    body = await request.body()
    if len(body) > 12 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Tệp xuất vượt quá giới hạn 12 MB.")
    try:
        fields = parse_qs(body.decode("utf-8"), keep_blank_values=True, strict_parsing=True)
    except (UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Dữ liệu xuất không hợp lệ.") from exc

    file_name = fields.get("file_name", [""])[0]
    content_type = fields.get("content_type", [""])[0]
    content = fields.get("content", [""])[0]
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}\.(csv|json)", file_name, flags=re.IGNORECASE):
        raise HTTPException(status_code=400, detail="Tên tệp xuất không hợp lệ.")
    media_types = {"csv": "text/csv; charset=utf-8", "json": "application/json; charset=utf-8"}
    extension = file_name.rsplit(".", 1)[-1].lower()
    if content_type != media_types[extension]:
        raise HTTPException(status_code=400, detail="Định dạng tệp xuất không khớp.")
    if extension == "json":
        try:
            json.loads(content)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail="Nội dung JSON không hợp lệ.") from exc

    return Response(
        content=content.encode("utf-8"),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{file_name}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.get(f"{API_PREFIX}/health", tags=["Hệ thống"])
def health(response: Response) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    version = read_manifest(VERSION_FILE)
    return {
        "status": "ok",
        "service": "V-MEST API",
        "api_version": app.version,
        "data_version": version.get("version_id"),
        "data_cutoff": version.get("data_cutoff", {}),
    }


@app.get(f"{API_PREFIX}/dashboard-data", tags=["Dữ liệu"])
def dashboard_data() -> Response:
    """Return the exact data snapshot embedded in the dashboard for no-reload refreshes."""
    global _DASHBOARD_DATA_CACHE
    page = ROOT / "dashboard.html"
    try:
        stat = page.stat()
        signature = (stat.st_mtime_ns, stat.st_size)
        if _DASHBOARD_DATA_CACHE and _DASHBOARD_DATA_CACHE[0] == signature:
            payload = _DASHBOARD_DATA_CACHE[1]
        else:
            html = page.read_text(encoding="utf-8")
            match = re.search(r"(?:const|let)\s+D\s*=\s*", html)
            if not match:
                raise HTTPException(status_code=503, detail="Dashboard chưa có snapshot dữ liệu hợp lệ.")
            try:
                payload, _ = json.JSONDecoder().raw_decode(html, match.end())
            except json.JSONDecodeError as error:
                raise HTTPException(status_code=503, detail="Snapshot dữ liệu trên dashboard không hợp lệ.") from error
            if not isinstance(payload, dict) or not isinstance(payload.get("latest"), dict):
                raise HTTPException(status_code=503, detail="Snapshot dữ liệu trên dashboard chưa đầy đủ.")
            _DASHBOARD_DATA_CACHE = (signature, payload)
    except OSError as error:
        raise HTTPException(status_code=503, detail="Chưa đọc được snapshot dữ liệu của dashboard.") from error
    manifest = read_manifest(VERSION_FILE)
    return JSONResponse(
        content={"data_version": payload.get("version", {}).get("id") or manifest.get("version_id"), "data": payload},
        headers={"Cache-Control": "no-store"},
    )


@app.get(f"{API_PREFIX}/metadata", tags=["Hệ thống"])
def metadata() -> dict[str, Any]:
    return {
        "data_version": read_manifest(VERSION_FILE),
        "analysis": read_manifest(ANALYSIS_FILE),
        "forecast_note": "Các giá trị 2026–2030 là kịch bản mô hình ngoài mẫu, không phải số liệu chính thức.",
    }


@app.get(f"{API_PREFIX}/datasets", tags=["Dữ liệu"])
def list_datasets() -> dict[str, Any]:
    files = sorted(DATA_ROOT.rglob("*.csv"), key=lambda path: (path.parent.as_posix().casefold(), path.name.casefold()))
    return {
        "data_version": read_manifest(VERSION_FILE).get("version_id"),
        "data_cutoff": data_cutoff(),
        "count": len(files),
        "datasets": [dataset_description(path.name, path) for path in files],
    }


@app.get(f"{API_PREFIX}/datasets/{{file_name}}", tags=["Dữ liệu"])
def get_dataset(
    file_name: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(1000, ge=1, le=10000),
    from_year: int | None = Query(None, ge=1900, le=2200),
    to_year: int | None = Query(None, ge=1900, le=2200),
) -> dict[str, Any]:
    if from_year is not None and to_year is not None and from_year > to_year:
        raise HTTPException(status_code=422, detail="from_year phải nhỏ hơn hoặc bằng to_year.")
    path = csv_path(file_name)
    columns, rows = read_csv_rows(path)
    if from_year is not None or to_year is not None:
        def in_range(row: dict[str, Any]) -> bool:
            year = year_of(row)
            if year is None:
                return False
            return (from_year is None or year >= from_year) and (to_year is None or year <= to_year)
        rows = [row for row in rows if in_range(row)]
    total = len(rows)
    return {
        "dataset": dataset_description(file_name, path),
        "data_cutoff": data_cutoff(),
        "offset": offset,
        "limit": limit,
        "total_rows": total,
        "rows": rows[offset:offset + limit],
    }


@app.get(f"{API_PREFIX}/operations/status", tags=["Vận hành dữ liệu"])
def operations_status() -> dict[str, Any]:
    manifest = read_manifest(VERSION_FILE)
    files = list(DATA_ROOT.rglob("*.csv"))
    return {
        "status": "ok",
        "version_id": manifest.get("version_id"),
        "created_utc": manifest.get("created_utc"),
        "retrieved_at_utc": manifest.get("retrieved_at_utc"),
        "data_cutoff": manifest.get("data_cutoff", {}),
        "dataset_count": len(files),
        "archive_url": f"/data_versions/{manifest['version_id']}.zip" if manifest.get("version_id") else None,
        "storage_mode": "source-controlled",
        "write_enabled": False,
        "publish_method": "GitHub commit followed by Render auto-deploy",
    }


@app.get(f"{API_PREFIX}/activity-comparison", tags=["Phân tích"])
def compare_economic_activities(
    period: str = Query("latest", min_length=1, max_length=24),
    area: str = Query("all", min_length=1, max_length=24),
    level: str = Query("activity", min_length=1, max_length=16),
    limit: int = Query(10, ge=0, le=10, description="Chỉ nhận 5, 10 hoặc 0 để hiển thị toàn bộ."),
    sort_by: str = Query("nominal", min_length=1, max_length=24),
    direction: str = Query("desc", min_length=1, max_length=4),
    search: str | None = Query(None, max_length=100),
) -> dict[str, Any]:
    """Return one filter-consistent comparison payload from the source CSVs."""
    file_names = [
        "du_lieu_gdp_nganh_chi_tiet.csv",
        "du_lieu_gdp_thuc_theo_nganh.csv",
        "du_lieu_gdp_nganh_chi_tiet_2026.csv",
    ]
    _, annual_rows = read_csv_rows(csv_path(file_names[0]))
    _, real_sector_rows = read_csv_rows(csv_path(file_names[1]))
    _, partial_rows = read_csv_rows(csv_path(file_names[2]))
    try:
        result = prepare_activity_comparison(
            annual_rows,
            real_sector_rows,
            partial_rows,
            period=period,
            area=area,
            level=level,
            limit=limit,
            sort_by=sort_by,
            direction=direction,
            search=search,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    result["insights"] = generate_insights(
        "activity-comparison",
        {
            **result,
            "source": result["source"],
        },
    )
    manifest = read_manifest(VERSION_FILE)
    result["data_version"] = manifest.get("version_id")
    result["data_cutoff"] = manifest.get("data_cutoff", {})
    result["insight_status"] = "ready" if result["insights"] else "insufficient_data"
    return result


@app.get(f"{API_PREFIX}/operations/datasets", tags=["Vận hành dữ liệu"])
def operations_datasets() -> dict[str, Any]:
    files = sorted(DATA_ROOT.rglob("*.csv"), key=lambda path: (path.parent.as_posix().casefold(), path.name.casefold()))
    return {"datasets": [dataset_description(path.name, path) | {"path": path.relative_to(ROOT).as_posix()} for path in files]}


@app.get(f"{API_PREFIX}/operations/versions", tags=["Vận hành dữ liệu"])
def operations_versions() -> dict[str, Any]:
    return {"versions": version_history()}


@app.post(f"{API_PREFIX}/operations/validate", tags=["Vận hành dữ liệu"])
async def validate_candidate(
    request: Request,
    dataset_path: str = Query(..., min_length=1, max_length=300),
) -> dict[str, Any]:
    """Non-mutating quality check; candidate content is held in memory only."""
    candidate = await request.body()
    return validate_candidate_csv(dataset_path, candidate)


@app.post(f"{API_PREFIX}/operations/package", tags=["Vận hành dữ liệu"])
async def package_candidate(
    request: Request,
    dataset_path: str = Query(..., min_length=1, max_length=300),
) -> Response:
    """Build a downloadable GitHub-ready candidate package without publishing it."""
    candidate = await request.body()
    report = validate_candidate_csv(dataset_path, candidate)
    if not report["ok"]:
        raise HTTPException(status_code=422, detail={"message": "Bản ứng viên chưa đạt kiểm tra.", "validation": report})

    current = read_manifest(VERSION_FILE)
    created = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    package_manifest = {
        "release_type": "candidate",
        "status": "not_published",
        "created_utc": created,
        "based_on_data_version": current.get("version_id"),
        "target_path": dataset_path,
        "candidate_sha256": report["candidate_sha256"],
        "validation": {
            "ok": report["ok"],
            "rows": report["candidate_rows"],
            "columns": report["columns"],
            "missing_cells": report["missing_cells"],
            "duplicate_rows": report["duplicate_rows"],
            "warnings": report["warnings"],
        },
        "publication_note": "Tệp chỉ là đề xuất. Đối chiếu nguồn, cập nhật đúng đường dẫn trong GitHub, xem diff và để Render triển khai sau khi commit được duyệt.",
    }
    readme = (
        "V-MEST - GOI DE XUAT CAP NHAT DU LIEU\n\n"
        "Tep CSV trong goi nam tai dung duong dan repo ghi trong V-MEST_release_manifest.json.\n"
        "Goi nay chua duoc phat hanh va khong thay doi du lieu dang chay.\n"
        "Hay doi chieu nguon, xem diff, commit vao GitHub; Render se tu dong deploy.\n"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.writestr(dataset_path, candidate)
        archive.writestr("V-MEST_release_manifest.json", json.dumps(package_manifest, ensure_ascii=False, indent=2))
        archive.writestr("README_phat_hanh.txt", readme)
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="vmest_data_candidate.zip"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@app.get(f"{API_PREFIX}/insights/{{section_id}}", tags=["Nhận định tự động"])
def automated_insights(
    section_id: str,
    from_year: int | None = Query(None, ge=1900, le=2200),
    to_year: int | None = Query(None, ge=1900, le=2200),
) -> dict[str, Any]:
    """Return deterministic insight sentences for one dashboard section."""
    if section_id not in SUPPORTED_INSIGHT_SECTIONS:
        raise HTTPException(
            status_code=404,
            detail={
                "message": "Mục nhận định chưa được hỗ trợ.",
                "available_sections": sorted(SUPPORTED_INSIGHT_SECTIONS),
            },
        )

    if from_year is not None and to_year is not None and from_year > to_year:
        raise HTTPException(status_code=422, detail="from_year phải nhỏ hơn hoặc bằng to_year.")

    if section_id == "overview":
        file_names = [
            "du_lieu_gdp_thuc_va_tang_truong.csv",
            "du_lieu_tang_truong_gdp_quy.csv",
            "du_lieu_cpi_cong_bo_thang.csv",
            "du_lieu_gdp_co_cau_3_nganh.csv",
            "du_lieu_du_bao_gdp_thuc_den_2030.csv",
        ]
        _, growth_rows = read_csv_rows(csv_path(file_names[0]))
        _, quarter_rows = read_csv_rows(csv_path(file_names[1]))
        _, cpi_rows = read_csv_rows(csv_path(file_names[2]))
        _, sector_rows = read_csv_rows(csv_path(file_names[3]))
        _, forecast_rows = read_csv_rows(csv_path(file_names[4]))
        rule_data: dict[str, Any] = {
            "growth_rows": growth_rows,
            "source": REAL_GDP_SOURCE,
            "quarter_rows": quarter_rows,
            "quarter_source": "NSO",
            "cpi_rows": cpi_rows,
            "cpi_source": "NSO",
            "sector_rows": sector_rows,
            "sector_source": SECTOR_SOURCE,
            "forecast_rows": forecast_rows,
        }
        title = "Tổng quan kinh tế Việt Nam"
    elif section_id == "gdp-real-structure":
        file_names = [
            "du_lieu_gdp_thuc_va_tang_truong.csv",
            "du_lieu_gdp_co_cau_3_nganh.csv",
        ]
        _, real_rows = read_csv_rows(csv_path(file_names[0]))
        _, sector_rows = read_csv_rows(csv_path(file_names[1]))
        rule_data = {
            "real_rows": real_rows,
            "real_source": REAL_GDP_SOURCE,
            "sector_rows": sector_rows,
            "sector_source": SECTOR_SOURCE,
        }
        title = "GDP thực và cơ cấu"
    elif section_id == "macro":
        file_names = [
            "du_lieu_cpi_cong_bo_thang.csv",
            "du_lieu_ty_gia_usd_vnd.csv",
        ]
        _, cpi_rows = read_csv_rows(csv_path(file_names[0]))
        _, fx_rows = read_csv_rows(csv_path(file_names[1]))
        rule_data = {
            "cpi_rows": cpi_rows,
            "cpi_source": "NSO",
            "fx_rows": fx_rows,
            "fx_source": "IMF IFS",
        }
        title = "Vĩ mô và tương quan"
    elif section_id == "growth-drivers":
        file_names = ["du_lieu_dong_gop_gdp_theo_chi_tieu.csv"]
        _, contribution_rows = read_csv_rows(csv_path(file_names[0]))
        rule_data = {
            "contribution_rows": contribution_rows,
            "source": "NSO",
        }
        title = "Động lực GDP"
    elif section_id == "trade":
        file_names = [
            "du_lieu_xuat_nhap_khau_thang.csv",
            "du_lieu_san_xuat_iip_tang_truong_thang.csv",
        ]
        _, trade_rows = read_csv_rows(csv_path(file_names[0]))
        _, iip_rows = read_csv_rows(csv_path(file_names[1]))
        rule_data = {
            "trade_rows": trade_rows,
            "trade_source": "NSO",
            "iip_rows": iip_rows,
            "iip_source": "NSO",
        }
        title = "Thương mại và IIP"
    elif section_id in {"agriculture", "industry", "services"}:
        file_names = ["du_lieu_gdp_nganh_chi_tiet_2026.csv"]
        _, sector_rows = read_csv_rows(csv_path(file_names[0]))
        rule_data = {
            "sector_rows": sector_rows,
            "source": SECTOR_SOURCE,
        }
        title = SECTORS[section_id]
    elif section_id == "retail-fdi":
        file_names = [
            "du_lieu_ban_le_tieu_dung_thang.csv",
            "du_lieu_fdi_luy_ke.csv",
        ]
        _, retail_rows = read_csv_rows(csv_path(file_names[0]))
        _, fdi_rows = read_csv_rows(csv_path(file_names[1]))
        rule_data = {
            "retail_rows": retail_rows,
            "retail_source": "NSO",
            "fdi_rows": fdi_rows,
            "fdi_source": "NSO",
        }
        title = "Bán lẻ và FDI"
    elif section_id == "regional":
        file_names = ["du_lieu_grdp_63_tinh_thanh.csv"]
        _, grdp_rows = read_csv_rows(csv_path(file_names[0]))
        rule_data = {
            "grdp_rows": grdp_rows,
            "source": "NSO PXWeb",
        }
        title = "GRDP địa phương"
    elif section_id == "hp-cycle":
        file_names = ["du_lieu_phan_ra_gdp_thuc_hang_nam.csv"]
        _, hp_rows = read_csv_rows(csv_path(file_names[0]))
        rule_data = {
            "hp_rows": hp_rows,
            "from_year": from_year,
            "to_year": to_year,
            "source": "World Bank WDI; chuỗi phân rã GDP thực V-MEST, HP λ=6,25",
        }
        title = "Xu hướng và chu kỳ GDP thực"
    else:  # Training Lab reads saved backtest artifacts; it never fits models on Render.
        file_names = [
            "so_sanh_hieu_qua_mo_hinh_theo_chan_troi.csv",
            "so_sanh_hieu_qua_mo_hinh_gdp_quy.csv",
        ]
        _, annual_rows = read_csv_rows(csv_path(file_names[0]))
        _, quarterly_rows = read_csv_rows(csv_path(file_names[1]))
        rule_data = {
            "annual_rows": annual_rows,
            "quarterly_rows": quarterly_rows,
            "source": "V-MEST backtest artifacts",
        }
        title = "Training Lab"

    statements = generate_insights(section_id, rule_data)
    manifest = read_manifest(VERSION_FILE)
    response = {
        "section_id": section_id,
        "section_title": title,
        "insight_status": "ready" if statements else "insufficient_data",
        "statements": statements,
        "method": "deterministic_rules",
        "version_id": manifest.get("version_id"),
        "data_cutoff": manifest.get("data_cutoff", {}),
        "source_files": file_names,
    }
    if section_id == "hp-cycle":
        response["display_rules"] = {
            "near_trend_abs_pct": HP_NEAR_TREND_THRESHOLD_PCT,
            "note": "Ngưỡng phân loại hiển thị; không phải ngưỡng kiểm định thống kê.",
        }
    return response


@app.get(f"{API_PREFIX}/summary", tags=["Phân tích"])
def summary() -> dict[str, Any]:
    annual = latest_row("du_lieu_gdp_tong_hop.csv")
    real = latest_row("du_lieu_gdp_thuc_va_tang_truong.csv")
    _, quarter_rows = read_csv_rows(csv_path("du_lieu_tang_truong_gdp_quy.csv"))
    quarterly = max(quarter_rows, key=lambda row: str(row.get("thoi_gian") or ""), default=None)
    _, cpi_index_rows = read_csv_rows(csv_path("du_lieu_cpi_phan_tich_thang.csv"))
    cpi_index = max(cpi_index_rows, key=lambda row: str(row.get("thoi_gian") or ""), default=None)
    _, cpi_release_rows = read_csv_rows(csv_path("du_lieu_cpi_cong_bo_thang.csv"))
    cpi_release = max(cpi_release_rows, key=lambda row: str(row.get("thoi_gian") or ""), default=None)
    return {
        "data_cutoff": data_cutoff(),
        "latest_annual_gdp": {
            "year": annual.get("nam") if annual else None,
            "nominal_gdp_usd": annual.get("gdp_danh_nghia_usd") if annual else None,
            "real_gdp_usd_2015": real.get("gdp_thuc_usd_2015") if real else None,
            "real_growth_percent": real.get("tang_truong_gdp_thuc_pct") if real else None,
            "nominal_unit": "USD current prices",
            "real_unit": "USD constant 2015 prices",
        },
        "latest_quarter": {
            "period": quarterly.get("thoi_gian") if quarterly else None,
            "growth_yoy_percent": quarterly.get("tang_truong_gdp_so_voi_cung_ky_pct") if quarterly else None,
            "status": quarterly.get("trang_thai") if quarterly else None,
        },
        "latest_cpi": {
            "period": cpi_release.get("thoi_gian") if cpi_release else None,
            "index": None,
            "inflation_yoy_percent": cpi_release.get("cpi_binh_quan_luy_ke_yoy_pct") if cpi_release else None,
            "status": cpi_release.get("trang_thai") if cpi_release else None,
            "source": cpi_release.get("nguon") if cpi_release else None,
            "release_date": cpi_release.get("ngay_cong_bo") if cpi_release else None,
        },
        "latest_cpi_index": {
            "period": cpi_index.get("thoi_gian") if cpi_index else None,
            "index": cpi_index.get("chi_so_cpi") if cpi_index else None,
            "status": cpi_index.get("trang_thai_chi_so") if cpi_index else None,
        },
        "forecast_note": "Dự báo đến 2030 là kịch bản mô hình, không phải số liệu chính thức.",
    }


@app.get(f"{API_PREFIX}/forecast", tags=["Dự báo"])
def forecast(
    model: str | None = None,
    from_year: int = Query(2026, ge=2026, le=2030),
    to_year: int = Query(2030, ge=2026, le=2030),
) -> dict[str, Any]:
    if from_year > to_year:
        raise HTTPException(status_code=422, detail="from_year phải nhỏ hơn hoặc bằng to_year.")
    _, rows = read_csv_rows(csv_path("du_lieu_du_bao_gdp_thuc_den_2030.csv"))
    available_models = sorted({str(row.get("mo_hinh")) for row in rows if row.get("mo_hinh")})
    if model is not None and model not in available_models:
        raise HTTPException(status_code=422, detail={"message": "Mô hình không tồn tại.", "available_models": available_models})
    selected = [
        row for row in rows
        if isinstance(row.get("nam_du_bao"), int)
        and from_year <= row["nam_du_bao"] <= to_year
        and (model is None or row.get("mo_hinh") == model)
    ]
    selected.sort(key=lambda row: (row["nam_du_bao"], str(row.get("mo_hinh"))))
    return {
        "target": "annual real GDP, constant 2015 USD",
        "methodology": "Expanding-window rolling-origin backtests; model projection is not official data.",
        "data_cutoff": data_cutoff(),
        "available_models": available_models,
        "model": model,
        "from_year": from_year,
        "to_year": to_year,
        "count": len(selected),
        "rows": selected,
    }


@app.get(f"{API_PREFIX}/model-comparison", tags=["So sánh"])
def model_comparison() -> dict[str, Any]:
    file_name = "so_sanh_hieu_qua_mo_hinh_du_bao.csv"
    columns, rows = read_csv_rows(csv_path(file_name))
    rows.sort(key=lambda row: float(row.get("MAPE_pct") or math.inf))
    return {"metric": "MAPE_pct", "columns": columns, "count": len(rows), "rows": rows}


@app.get(f"{API_PREFIX}/backtest-arena", tags=["Kiểm định mô hình"])
def backtest_arena(
    cutoff_year: str = Query("2019", pattern="^(2008|2019|2021|LATEST)$"),
    horizon: int = Query(3, ge=1, le=5),
) -> dict[str, Any]:
    """Serve an offline-computed annual GDP cutoff scenario without model fitting."""
    artifact_path = DATA_ROOT / "derived" / "forecast" / "backtest_arena.json"
    if not artifact_path.is_file():
        raise HTTPException(
            status_code=503,
            detail="Chưa có artifact đấu trường mô hình. Hãy chạy scripts/build_backtest_arena.py.",
        )
    artifact = read_manifest(artifact_path)
    if not artifact:
        raise HTTPException(status_code=503, detail="Artifact đấu trường mô hình không đọc được.")
    selected = next((
        scenario for scenario in artifact.get("scenarios", [])
        if scenario.get("cutoff_key") == cutoff_year and scenario.get("horizon") == horizon
    ), None)
    if selected is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kịch bản kiểm định đã tiền tính.")
    metrics = sorted(
        selected.get("metrics", []),
        key=lambda row: (
            row.get("rmse_usd_2015") is None,
            row.get("rmse_usd_2015") if row.get("rmse_usd_2015") is not None else math.inf,
            row.get("mae_usd_2015") if row.get("mae_usd_2015") is not None else math.inf,
        ),
    )
    return {
        "target": artifact.get("target", {}),
        "methodology": artifact.get("methodology", {}),
        "generated_at_utc": artifact.get("generated_at_utc"),
        "supported_cutoffs": artifact.get("supported_cutoffs", []),
        "supported_horizons": artifact.get("supported_horizons", []),
        "ranking_metric": "RMSE, then MAE (lower is better)",
        "scenario": {**selected, "metrics": metrics},
    }


@app.get(f"{API_PREFIX}/grdp", tags=["So sánh"])
def regional_grdp(
    year: int = Query(2025, ge=2018, le=2025),
    level: str = Query("region", pattern="^(region|province)$"),
) -> dict[str, Any]:
    file_name = "du_lieu_grdp_63_tinh_thanh.csv"
    _, rows = read_csv_rows(csv_path(file_name))
    geography_type = "vung_thong_ke" if level == "region" else "tinh_thanh_63_truyen_thong"
    selected = [row for row in rows if row.get("nam") == year and row.get("loai_dia_ban") == geography_type]
    selected.sort(key=lambda row: float(row.get("quy_mo_grdp_vnd") or 0), reverse=True)
    return {
        "year": year,
        "level": level,
        "count": len(selected),
        "unit": "billion VND, current prices",
        "note": "Không cộng GRDP cấp tỉnh và cấp vùng trong cùng một tổng.",
        "rows": selected,
    }


@app.get(f"{API_PREFIX}/sectors", tags=["Ngành kinh tế"])
def list_sectors() -> dict[str, Any]:
    """Summarize the three GDP sectors without mixing annual and partial-year values."""
    _, annual_rows = read_csv_rows(csv_path("du_lieu_gdp_nganh_chi_tiet.csv"))
    _, partial_rows = read_csv_rows(csv_path("du_lieu_gdp_nganh_chi_tiet_2026.csv"))
    sectors = []
    for code, title in SECTORS.items():
        rows = [row for row in annual_rows if row.get("khu_vuc_ma") == code]
        years = sorted({row["nam"] for row in rows if isinstance(row.get("nam"), int)})
        activities = sorted({str(row["hoat_dong_kinh_te"]) for row in rows if row.get("hoat_dong_kinh_te")})
        latest_partial_periods = sorted({
            str(row["ky"]) for row in partial_rows
            if row.get("khu_vuc_ma") == code and row.get("ky")
        })
        sectors.append({
            "code": code,
            "title": title,
            "annual_from": years[0] if years else None,
            "annual_to": years[-1] if years else None,
            "activity_count": len(activities),
            "activities": activities,
            "partial_periods": latest_partial_periods,
        })
    return {
        "count": len(sectors),
        "data_cutoff": data_cutoff(),
        "sectors": sectors,
        "note": "GDP 2026 quý III/9 tháng là số ước tính theo kỳ, không phải quy mô GDP cả năm.",
    }


@app.get(f"{API_PREFIX}/sectors/{{sector_code}}", tags=["Ngành kinh tế"])
def sector_detail(
    sector_code: str,
    from_year: int = Query(2005, ge=1980, le=2200),
    to_year: int = Query(2025, ge=1980, le=2200),
    activity: str | None = Query(None, min_length=1, max_length=160),
) -> dict[str, Any]:
    """Return published annual sector/activity rows and separately labeled 2026 releases."""
    code = sector_code.strip().lower()
    if code not in SECTORS:
        raise HTTPException(
            status_code=404,
            detail={"message": "Mã khu vực không hợp lệ.", "available_sectors": list(SECTORS)},
        )
    if from_year > to_year:
        raise HTTPException(status_code=422, detail="from_year phải nhỏ hơn hoặc bằng to_year.")

    _, all_annual_rows = read_csv_rows(csv_path("du_lieu_gdp_nganh_chi_tiet.csv"))
    sector_rows = [
        row for row in all_annual_rows
        if row.get("khu_vuc_ma") == code
        and isinstance(row.get("nam"), int)
        and from_year <= row["nam"] <= to_year
    ]
    all_activities = sorted({
        str(row["hoat_dong_kinh_te"]) for row in all_annual_rows
        if row.get("khu_vuc_ma") == code and row.get("hoat_dong_kinh_te")
    })
    if activity is not None:
        selected_activity = activity.strip()
        if selected_activity not in all_activities:
            raise HTTPException(
                status_code=422,
                detail={"message": "Hoạt động kinh tế không thuộc khu vực này.", "available_activities": all_activities},
            )
        sector_rows = [row for row in sector_rows if row.get("hoat_dong_kinh_te") == selected_activity]

    _, all_partial_rows = read_csv_rows(csv_path("du_lieu_gdp_nganh_chi_tiet_2026.csv"))
    partial_rows = [
        row for row in all_partial_rows
        if row.get("khu_vuc_ma") == code
        and (activity is None or row.get("hoat_dong_kinh_te") == activity.strip())
    ]
    sector_rows.sort(key=lambda row: (row["nam"], str(row.get("hoat_dong_kinh_te"))))
    partial_rows.sort(key=lambda row: (str(row.get("ky")), str(row.get("hoat_dong_kinh_te"))))
    return {
        "sector_code": code,
        "sector_title": SECTORS[code],
        "activity_filter": activity.strip() if activity else None,
        "annual_period": {"from_year": from_year, "to_year": to_year},
        "annual_count": len(sector_rows),
        "annual_rows": sector_rows,
        "partial_2026_count": len(partial_rows),
        "partial_2026_rows": partial_rows,
        "available_activities": all_activities,
        "units": {
            "gdp_hien_hanh_ty_vnd": "billion VND, current prices",
            "gdp_thuc_ty_vnd_theo_bang_nguon": "billion VND, source constant-price basis",
            "tang_truong_gdp_thuc_yoy_pct": "percent year over year",
        },
        "note": "Không cộng hoạt động cấp cha với hoạt động cấp con. Bản ghi 2026 là tăng trưởng/cơ cấu theo quý hoặc 9 tháng, không phải mức GDP năm.",
        "data_cutoff": data_cutoff(),
    }


