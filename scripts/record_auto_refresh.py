"""Record the last successful auto-refresh that changed source data."""
from __future__ import annotations

import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in __import__("sys").path:
    __import__("sys").path.insert(0, str(ROOT))

from data_paths import data_path


def latest(name: str, period_column: str) -> str | None:
    path = data_path(name)
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        values = [str(row.get(period_column, "")).strip() for row in rows]
    values = [value for value in values if value]
    return max(values) if values else None


def latest_record(name: str, sort_column: str = "thoi_gian") -> dict[str, str] | None:
    path = data_path(name)
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    return max(rows, key=lambda row: str(row.get(sort_column) or ""), default=None)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cpi_release = latest_record("du_lieu_cpi_cong_bo_thang.csv")
    trade = latest_record("du_lieu_xuat_nhap_khau_thang.csv")
    retail = latest_record("du_lieu_ban_le_tieu_dung_thang.csv")
    fdi = latest_record("du_lieu_fdi_luy_ke.csv")
    iip_growth = latest_record("du_lieu_san_xuat_iip_tang_truong_thang.csv")
    quarterly = latest_record("du_lieu_tang_truong_gdp_quy.csv")
    vintage_index = ROOT / "data" / "source_vintages" / "nso" / "index.csv"
    vintage_info_path = vintage_index.with_name("archive_manifest.json")
    vintage_info = json.loads(vintage_info_path.read_text(encoding="utf-8")) if vintage_info_path.is_file() else {}
    vintage_rows = []
    if vintage_index.is_file():
        with vintage_index.open("r", encoding="utf-8-sig", newline="") as stream:
            vintage_rows = list(csv.DictReader(stream))
    vintage_metadata = {
        "index": "data/source_vintages/nso/index.csv",
        "manifest": "data/source_vintages/nso/archive_manifest.json",
        "archive_started_at_utc": vintage_info.get("archive_started_at_utc"),
        "indexed_source_versions": len(vintage_rows),
        "historical_backfill_completed_at_utc": vintage_info.get("historical_backfill_completed_at_utc"),
        "historical_backfill_hash_matched_prior_observations": vintage_info.get("historical_backfill_hash_matched_prior_observations", 0),
        "capture_policy": "Lưu nguyên byte trang thông cáo NSO theo SHA-256; giữ riêng mọi nội dung khác nhau của cùng kỳ.",
        "time_semantics": "Thời điểm thu thập thực tế được lưu riêng với ngày công bố; thời điểm quan sát cũ chỉ được dùng khi hash trùng chính xác.",
        "historical_backfill_policy": "Backfill phản ánh trạng thái hiện tại khi nhập, không phải nội dung gốc tại ngày công bố.",
    }
    lineage = latest_record("auto_refresh_lineage.csv", "retrieved_at_utc")
    manifest = {
        "status": "ok",
        "last_successful_data_update_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "check_interval_hours": 6,
        "latest_periods": {
            "annual_gdp_nominal": latest("GDP_Vietnam_Annual.csv", "Year"),
            "annual_gdp_real": latest("du_lieu_gdp_thuc_va_tang_truong.csv", "nam"),
            "cpi_monthly_index": latest("du_lieu_lam_phat_cpi.csv", "thoi_gian"),
            "cpi_official_release": cpi_release.get("thoi_gian") if cpi_release else None,
            "exchange_rate_monthly": latest("du_lieu_ty_gia_usd_vnd.csv", "thoi_gian"),
            "quarterly_gdp_growth": quarterly.get("thoi_gian") if quarterly else None,
            "trade_monthly": trade.get("thoi_gian") if trade else None,
            "retail_monthly": retail.get("thoi_gian") if retail else None,
            "fdi_cumulative": fdi.get("thoi_gian") if fdi else None,
            "iip_growth_monthly": iip_growth.get("thoi_gian") if iip_growth else None,
            "last_lineage_capture_utc": lineage.get("retrieved_at_utc") if lineage else None,
        },
        "schedule": "GitHub Actions kiểm tra mỗi 6 giờ; có thể chạy thủ công.",
        "policy": "Chỉ phát hành khi tải nguồn thành công, kiểm tra dữ liệu đạt và nội dung nguồn thay đổi. Không tự tạo quan sát khi nguồn chưa công bố.",
        "automated_coverage": [
            "World Bank WDI: GDP danh nghĩa, GDP thực và giá trị ngành theo năm.",
            "NSO PXWeb: các bảng dữ liệu năm và CPI; IMF IFS: tỷ giá tháng.",
            "NSO thông cáo: GDP tăng trưởng quý; thương mại, bán lẻ, FDI lũy kế và tốc độ tăng IIP theo tháng.",
            "Mỗi kỳ NSO mới lưu URL nguồn, SHA-256 nội dung nguồn, thời điểm tải và snapshot dữ liệu.",
        ],
        "sources": {
            "World Bank WDI": {
                "url": "https://api.worldbank.org/v2/country/VNM/indicator/NY.GDP.MKTP.KD?date=1985:2026&format=json&per_page=1000",
                "latest_annual_gdp_year": latest("GDP_Vietnam_Annual.csv", "Year"),
                "latest_real_gdp_year": latest("du_lieu_gdp_thuc_va_tang_truong.csv", "nam"),
                "datasets": ["GDP_Vietnam_Annual.csv", "du_lieu_gdp_quoc_gia_co_cau_nganh.csv", "du_lieu_gdp_thuc_va_tang_truong.csv"],
            },
            "NSO PXWeb CPI index": {
                "url": "https://pxweb.nso.gov.vn/pxweb/en/E%2011.%20CPI/E%2011.%20CPI__Px_E_11/E11.07.px/",
                "latest_observation": latest("du_lieu_lam_phat_cpi.csv", "thoi_gian"),
                "note": "Mức chỉ số PXWeb có thể đổi gốc; không dùng tỷ lệ qua điểm gãy gốc.",
                "datasets": ["du_lieu_lam_phat_cpi.csv", "du_lieu_cpi_phan_tich_thang.csv"],
            },
            "NSO official monthly CPI releases": {
                "url": "https://www.nso.gov.vn/en/cpi/",
                "latest_observation": cpi_release.get("thoi_gian") if cpi_release else None,
                "latest_report_url": cpi_release.get("nguon") if cpi_release else None,
                "note": "Tỷ lệ CPI tháng được sao chép nguyên trạng từ thông cáo NSO; tách khỏi mức chỉ số.",
                "datasets": ["du_lieu_cpi_cong_bo_thang.csv"],
            },
            "NSO monthly economic releases": {
                "url": trade.get("nguon") if trade else "https://www.nso.gov.vn/bao-cao-tinh-hinh-kinh-te-xa-hoi-hang-thang/",
                "latest_trade_period": trade.get("thoi_gian") if trade else None,
                "latest_retail_period": retail.get("thoi_gian") if retail else None,
                "latest_fdi_period": fdi.get("thoi_gian") if fdi else None,
                "latest_iip_growth_period": iip_growth.get("thoi_gian") if iip_growth else None,
                "datasets": [
                    "du_lieu_xuat_nhap_khau_thang.csv",
                    "du_lieu_ban_le_tieu_dung_thang.csv",
                    "du_lieu_fdi_luy_ke.csv",
                    "du_lieu_san_xuat_iip_tang_truong_thang.csv",
                ],
            },
            "NSO quarterly GDP release": {
                "url": quarterly.get("nguon") if quarterly else "https://www.nso.gov.vn/tai-khoan-quoc-gia/thong-cao-bao-chi/",
                "latest_period": quarterly.get("thoi_gian") if quarterly else None,
                "datasets": ["du_lieu_tang_truong_gdp_quy.csv"],
            },
            "IMF Exchange Rates": {
                "url": "https://api.imf.org/external/sdmx/3.0/data/dataflow/IMF.STA/ER/+/VNM.XDC_USD.PA_RT.M?startPeriod=1980-01&endPeriod=2026-12&format=jsondata",
                "latest_observation": latest("du_lieu_ty_gia_usd_vnd.csv", "thoi_gian"),
                "datasets": ["du_lieu_ty_gia_usd_vnd.csv", "du_lieu_fx_bien_dong_thang.csv"],
            },
            "NSO PXWeb annual tables and World Bank commodity prices": {
                "method": "Tải lại các bảng PXWeb và bảng giá hàng hóa World Bank trong mỗi lần kiểm tra.",
                "datasets": ["dữ liệu NSO theo năm", "du_lieu_gia_hang_hoa_quoc_te.csv"],
            },
        },
        "not_yet_automated": [
            "Mức chỉ số IIP tháng theo nền 2015=100 vẫn lấy từ workbook NSO; hiện phần tăng trưởng tháng/cùng kỳ/lũy kế được đồng bộ từ thông cáo.",
        ],
        "limitations": [
            "Không thể khôi phục nội dung nguồn đã bị hiệu chỉnh trước khi bắt đầu lưu vintage, trừ trường hợp nội dung hiện tại khớp chính xác SHA-256 đã có trong lineage.",
            "Các trang lịch sử được backfill mang trạng thái lúc nhập và không được xem là phiên bản đầu tiên tại ngày công bố.",
        ],
        "source_vintage_archive": vintage_metadata,
        "deployment": "Khi có thay đổi nguồn hợp lệ, GitHub lưu phiên bản mới và Render tự triển khai theo commit.",
    }
    target = ROOT / "auto_refresh_manifest.json"
    target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Đã ghi trạng thái đồng bộ: {target}")


if __name__ == "__main__":
    main()

