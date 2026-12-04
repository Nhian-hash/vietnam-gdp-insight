"""Fail-closed checks for scheduled upstream data refreshes."""
from __future__ import annotations

import csv
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_paths import data_path

LEGACY_VERSION_ID = re.compile(r"gdp-([0-9a-f]{12})")
DATED_VERSION_ID = re.compile(r"gdp-(\d{8})-([0-9a-f]{6})")


def read_rows(name: str) -> list[dict[str, str]]:
    path = data_path(name)
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def unique_nonempty(rows: list[dict[str, str]], key: str, label: str) -> list[str]:
    values = [row.get(key, "").strip() for row in rows]
    require(bool(values) and all(values), f"{label}: thiếu giá trị khóa {key}")
    require(len(values) == len(set(values)), f"{label}: có khóa trùng ở {key}")
    return values


def month_age(period: str) -> int:
    year, month = map(int, period[:7].split("-"))
    today = date.today()
    return (today.year - year) * 12 + today.month - month


def validate_version_id(version_id: str, fingerprint: str) -> None:
    require(bool(re.fullmatch(r"[0-9a-f]{64}", fingerprint)), "Manifest phiên bản có fingerprint SHA-256 sai định dạng")
    legacy_match = LEGACY_VERSION_ID.fullmatch(version_id)
    dated_match = DATED_VERSION_ID.fullmatch(version_id)
    require(legacy_match is not None or dated_match is not None, "Manifest có mã phiên bản không đúng định dạng")

    if legacy_match:
        require(legacy_match.group(1) == fingerprint[:12], "Mã phiên bản cũ không khớp fingerprint")
        return

    require(dated_match is not None, "Manifest có mã phiên bản không đúng định dạng")
    date_code, hash_prefix = dated_match.groups()
    try:
        parsed_date = datetime.strptime(date_code, "%d%m%Y")
    except ValueError as exc:
        raise RuntimeError("Mã phiên bản có ngày DDMMYYYY không hợp lệ") from exc
    require(parsed_date.strftime("%d%m%Y") == date_code, "Mã phiên bản có ngày DDMMYYYY không hợp lệ")
    require(hash_prefix == fingerprint[:6], "Mã phiên bản không khớp fingerprint")


def validate_monthly_source(name: str, period_key: str, label: str) -> tuple[list[dict[str, str]], list[str]]:
    rows = read_rows(name)
    periods = unique_nonempty(rows, period_key, label)
    require(periods == sorted(periods), f"{label}: chuỗi chưa được sắp xếp theo thời gian")
    require(periods[-1][:7] <= date.today().strftime("%Y-%m"), f"{label}: có kỳ quan sát nằm trong tương lai")
    require(month_age(periods[-1]) <= 2, f"{label}: nguồn mới nhất đã cũ hơn hai tháng")
    latest_row = max(rows, key=lambda row: row.get(period_key, ""))
    require(latest_row.get("nguon", "").startswith("https://www.nso.gov.vn/"), f"{label}: thiếu URL nguồn NSO ở kỳ mới nhất")
    require(bool(latest_row.get("trang_thai", "").strip()), f"{label}: thiếu trạng thái công bố ở kỳ mới nhất")
    return rows, periods


def main() -> None:
    annual = read_rows("GDP_Vietnam_Annual.csv")
    annual_years = unique_nonempty(annual, "Year", "World Bank GDP danh nghĩa")
    require(annual_years == sorted(annual_years), "World Bank GDP danh nghĩa chưa được sắp xếp theo năm")
    require("2025" in annual_years, "World Bank GDP danh nghĩa không còn quan sát năm 2025")
    for row in annual:
        value = float(row["GDP_USD"])
        require(value > 0, f"GDP danh nghĩa không dương tại năm {row['Year']}")

    real = read_rows("du_lieu_gdp_thuc_va_tang_truong.csv")
    real_years = unique_nonempty(real, "nam", "World Bank GDP thực")
    require("2025" in real_years, "World Bank GDP thực không còn quan sát năm 2025")
    require(all(float(row["gdp_thuc_usd_2015"]) > 0 for row in real), "GDP thực có giá trị không dương")

    cpi = read_rows("du_lieu_lam_phat_cpi.csv")
    cpi_dates = unique_nonempty(cpi, "thoi_gian", "NSO CPI")
    require(len(cpi) >= 60, "NSO CPI trả về ít hơn 60 quan sát tháng")
    require(cpi_dates == sorted(cpi_dates), "NSO CPI chưa được sắp xếp theo thời gian")
    require(all(float(row["chi_so_cpi"]) > 0 for row in cpi), "NSO CPI có giá trị không dương")
    require(cpi_dates[-1][:7] <= date.today().strftime("%Y-%m"), "NSO CPI có kỳ quan sát nằm trong tương lai")

    cpi_release = read_rows("du_lieu_cpi_cong_bo_thang.csv")
    release_dates = unique_nonempty(cpi_release, "thoi_gian", "NSO CPI công bố tháng")
    require(release_dates == sorted(release_dates), "NSO CPI công bố tháng chưa được sắp xếp theo thời gian")
    require(release_dates[-1][:7] <= date.today().strftime("%Y-%m"), "NSO CPI công bố có kỳ nằm trong tương lai")
    latest_release_date = datetime.strptime(release_dates[-1], "%Y-%m-%d").date()
    age_months = (date.today().year - latest_release_date.year) * 12 + date.today().month - latest_release_date.month
    require(age_months <= 2, f"NSO CPI release đã cũ {age_months} tháng; dừng phát hành để cập nhật nguồn")
    for row in cpi_release:
        month_over_month = float(row["cpi_thay_doi_so_voi_thang_truoc_pct"])
        year_over_year = float(row["cpi_thay_doi_cung_ky_pct"])
        require(-15 <= month_over_month <= 15, f"CPI tháng ngoài ngưỡng kiểm tra tại {row['thoi_gian']}")
        require(-20 <= year_over_year <= 30, f"CPI cùng kỳ ngoài ngưỡng kiểm tra tại {row['thoi_gian']}")
        require(row.get("trang_thai") == "cong_bo_chinh_thuc_nso", f"CPI không mang trạng thái NSO chính thức tại {row['thoi_gian']}")
        require(row.get("nguon", "").startswith("https://www.nso.gov.vn/"), f"Thiếu URL nguồn NSO tại {row['thoi_gian']}")

    fx = read_rows("du_lieu_ty_gia_usd_vnd.csv")
    fx_dates = unique_nonempty(fx, "thoi_gian", "IMF tỷ giá")
    require(len(fx) >= 120, "IMF tỷ giá trả về ít hơn 120 tháng")
    require(fx_dates == sorted(fx_dates), "IMF tỷ giá chưa được sắp xếp theo thời gian")
    require(all(float(row["ty_gia_usd_vnd"]) > 0 for row in fx), "IMF tỷ giá có giá trị không dương")
    require(fx_dates[-1][:7] <= date.today().strftime("%Y-%m"), "IMF tỷ giá có kỳ quan sát nằm trong tương lai")

    trade, trade_periods = validate_monthly_source("du_lieu_xuat_nhap_khau_thang.csv", "thoi_gian", "NSO thương mại tháng")
    require(len(trade) >= 2, "NSO thương mại tháng có ít hơn hai kỳ")
    for row in trade:
        exports = float(row["kim_ngach_xuat_khau_usd"])
        imports = float(row["kim_ngach_nhap_khau_usd"])
        balance = float(row["can_can_thuong_mai_usd"])
        require(exports > 0 and imports > 0, f"Kim ngạch không dương tại {row['thoi_gian']}")
        require(abs(balance - (exports - imports)) <= 1.0, f"Cán cân thương mại không khớp phép trừ tại {row['thoi_gian']}")

    retail, retail_periods = validate_monthly_source("du_lieu_ban_le_tieu_dung_thang.csv", "thoi_gian", "NSO bán lẻ tháng")
    require(len(retail) >= 2, "NSO bán lẻ tháng có ít hơn hai kỳ")
    for row in retail:
        require(float(row["tong_muc_ban_le_vnd"]) > 0, f"Bán lẻ không dương tại {row['thoi_gian']}")
        for column in ("tang_truong_danh_nghia_yoy_pct", "tang_truong_thuc_yoy_luy_ke_pct"):
            require(-50 <= float(row[column]) <= 100, f"{column} ngoài dải kiểm tra tại {row['thoi_gian']}")

    fdi, fdi_periods = validate_monthly_source("du_lieu_fdi_luy_ke.csv", "thoi_gian", "NSO FDI lũy kế")
    require(len(fdi) >= 2, "NSO FDI lũy kế có ít hơn hai kỳ")
    for row in fdi:
        require(float(row["von_fdi_dang_ky_tong_hop_usd"]) > 0, f"FDI đăng ký không dương tại {row['thoi_gian']}")
        require(float(row["von_fdi_thuc_hien_luy_ke_usd"]) > 0, f"FDI thực hiện không dương tại {row['thoi_gian']}")

    iip_growth, iip_periods = validate_monthly_source("du_lieu_san_xuat_iip_tang_truong_thang.csv", "thoi_gian", "NSO tăng trưởng IIP tháng")
    for row in iip_growth:
        for column in ("tang_truong_mom_pct", "tang_truong_yoy_pct", "tang_truong_luy_ke_yoy_pct"):
            value = float(row[column])
            require(-60 <= value <= 150, f"{column} ngoài dải kiểm tra tại {row['thoi_gian']}")

    quarterly = read_rows("du_lieu_tang_truong_gdp_quy.csv")
    quarter_periods = unique_nonempty(quarterly, "thoi_gian", "NSO tăng trưởng GDP quý")
    require(quarter_periods == sorted(quarter_periods), "NSO GDP quý chưa được sắp xếp theo thời gian")
    for row in quarterly:
        value = float(row["tang_truong_gdp_so_voi_cung_ky_pct"])
        require(0 < value < 30, f"Tăng trưởng GDP quý ngoài dải kiểm tra tại {row['thoi_gian']}")
        require(row.get("nguon", "").startswith("https://www.nso.gov.vn/"), f"Thiếu URL NSO cho GDP quý {row['thoi_gian']}")
    latest_quarter = quarter_periods[-1]
    quarter_year, quarter_num = int(latest_quarter[:4]), int(latest_quarter[-1])
    today = date.today()
    current_quarter = (today.month - 1) // 3 + 1
    quarter_age = (today.year - quarter_year) * 4 + current_quarter - quarter_num
    require(0 <= quarter_age <= 2, f"Tăng trưởng GDP quý mới nhất ngoài thời hạn kiểm tra: {quarter_age} quý")

    lineage = read_rows("auto_refresh_lineage.csv")
    require(bool(lineage), "Thiếu lịch sử truy xuất nguồn gốc NSO")
    lineage_keys = [(row.get("dataset", ""), row.get("period", ""), row.get("source_sha256", "")) for row in lineage]
    require(all(all(key) for key in lineage_keys), "Lineage thiếu dataset, kỳ hoặc hash nguồn")
    require(len(lineage_keys) == len(set(lineage_keys)), "Lineage có bản ghi nguồn trùng")
    for row in lineage:
        require(bool(re.fullmatch(r"[0-9a-f]{64}", row["source_sha256"])), "Lineage có SHA-256 sai định dạng")
        require(row.get("source_url", "").startswith("https://www.nso.gov.vn/"), "Lineage thiếu URL NSO")
        require(bool(row.get("retrieved_at_utc", "")), "Lineage thiếu thời điểm tải UTC")
        try:
            datetime.fromisoformat(row["retrieved_at_utc"].replace("Z", "+00:00"))
        except ValueError as exc:
            raise RuntimeError("Lineage có thời điểm tải không đúng ISO-8601") from exc

    for name in ("kiem_tra_chat_luong_du_lieu.csv", "kiem_tra_du_lieu_mo_rong.csv"):
        try:
            checks = read_rows(name)
        except FileNotFoundError:
            continue
        status_column = "ket_qua" if checks and "ket_qua" in checks[0] else "trang_thai"
        failures = [row for row in checks if row.get(status_column, "").strip().lower() not in {"dat", "ok", "pass"}]
        require(not failures, f"{name}: {len(failures)} kiểm tra chưa đạt; dừng phát hành để rà soát")

    version_manifest_path = ROOT / "data_version_manifest.json"
    try:
        version_manifest = json.loads(version_manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("Không đọc được data_version_manifest.json") from exc
    validate_version_id(
        str(version_manifest.get("version_id", "")),
        str(version_manifest.get("fingerprint_sha256", "")),
    )

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(
        "Nguồn đạt kiểm tra: "
        f"GDP World Bank đến {annual_years[-1]}, CPI index NSO đến {cpi_dates[-1][:7]}, "
        f"CPI công bố NSO đến {release_dates[-1][:7]}, tỷ giá IMF đến {fx_dates[-1][:7]}, "
        f"thương mại/bán lẻ/FDI/IIP đến {max(trade_periods[-1], retail_periods[-1], fdi_periods[-1], iip_periods[-1])[:7]}, "
        f"GDP quý đến {latest_quarter}."
    )


if __name__ == "__main__":
    main()

