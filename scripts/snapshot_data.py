"""Create an immutable, content-addressed snapshot of the refreshed GDP inputs."""
from __future__ import annotations

import hashlib
import csv
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_paths import data_path

SNAPSHOT_FILES = [
    "GDP_VNM.xlsx",
    "quarterly_gdp_download_manifest.json",
    "quarterly_gdp_source_manifest.json",
    "du_lieu_gdp_quy_muc_thuc_gia_2010.csv",
    "du_lieu_gdp_quy_muc_thuc_gia_2020.csv",
    "doi_chieu_gdp_thuc_quy_va_nam.csv",
    "du_lieu_du_bao_gdp_quy_backtest.csv",
    "so_sanh_hieu_qua_mo_hinh_gdp_quy.csv",
    "nowcast_monthly_inputs.csv",
    "nowcast_monthly_inputs_manifest.json",
    "gdp_quarterly_nowcast.json",
    "manifest_phan_tich_gdp_quy.json",
    "kiem_tra_chat_luong_du_lieu.csv",
    "GDP_Vietnam_Annual.csv",
    "du_lieu_gdp_tong_hop.csv",
    "du_lieu_gdp_thuc_va_tang_truong.csv",
    "du_lieu_gdp_co_cau_3_nganh.csv",
    "du_lieu_tang_truong_gdp_quy.csv",
    "du_lieu_lam_phat_cpi.csv",
    "du_lieu_cpi_cong_bo_thang.csv",
    "du_lieu_cpi_phan_tich_thang.csv",
    "du_lieu_ty_gia_usd_vnd.csv",
    "du_lieu_xuat_nhap_khau_thang.csv",
    "du_lieu_xuat_nhap_khau_thang_2026.csv",
    "du_lieu_san_xuat_iip_thang_2026.csv",
    "du_lieu_san_xuat_iip_tang_truong_thang.csv",
    "du_lieu_ban_le_tieu_dung_thang.csv",
    "du_lieu_grdp_63_tinh_thanh.csv",
    "du_lieu_ban_le_tieu_dung_thang_2026.csv",
    "du_lieu_fdi_dau_tu.csv",
    "du_lieu_fdi_luy_ke.csv",
    "du_lieu_fdi_luy_ke_2026.csv",
    "auto_refresh_lineage.csv",
    "du_lieu_chi_so_kinh_te_hang_nam.csv",
    "du_lieu_gdp_theo_chi_tieu.csv",
    "du_lieu_dong_gop_gdp_theo_chi_tieu.csv",
    "du_lieu_gdp_thuc_theo_nganh.csv",
    "du_lieu_gdp_nganh_chi_tiet.csv",
    "du_lieu_gdp_nganh_chi_tiet_2026.csv",
    "du_lieu_lao_dong_theo_nganh.csv",
    "du_lieu_nang_suat_lao_dong.csv",
    "du_lieu_nang_suat_thuc_theo_khu_vuc.csv",
    "du_lieu_that_nghiep_vung.csv",
    "du_lieu_dau_tu_theo_loai_hinh.csv",
    "du_lieu_dau_tu_theo_nganh_thuc.csv",
    "du_lieu_tai_khoa_ngan_sach.csv",
    "du_lieu_tin_dung_du_no.csv",
    "du_lieu_lai_suat_ngan_hang.csv",
    "du_lieu_can_can_thanh_toan.csv",
    "du_lieu_dong_gop_tfp.csv",
    "du_lieu_gia_hang_hoa_quoc_te.csv",
    "du_lieu_so_sanh_dong_luc_gdp.csv",
    "du_lieu_tuong_quan_dong_luc_gdp.csv",
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    files = []
    for name in SNAPSHOT_FILES:
        path = data_path(name)
        if not path.is_file():
            continue
        files.append({
            "file": name,
            "path": path.relative_to(ROOT).as_posix(),
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        })
    # Keep the vintage index/metadata inside each data snapshot while the
    # immutable source payloads remain separately addressable in the repo.
    vintage_index_path = ROOT / "data" / "source_vintages" / "nso" / "index.csv"
    vintage_info_path = vintage_index_path.with_name("archive_manifest.json")
    for display_name, path in (
        ("nso_source_vintage_index.csv", vintage_index_path),
        ("nso_source_vintage_archive_manifest.json", vintage_info_path),
    ):
        if path.is_file():
            files.append({
                "file": display_name,
                "path": path.relative_to(ROOT).as_posix(),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            })
    if not files:
        raise RuntimeError("No snapshot input files were found")

    # Version identity depends on the standardized data inputs, not on run time.
    content_files = files
    fingerprint_input = json.dumps(content_files, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    fingerprint = hashlib.sha256(fingerprint_input).hexdigest()
    created = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    refresh_path = ROOT / "refresh_manifest.json"
    refresh = json.loads(refresh_path.read_text(encoding="utf-8")) if refresh_path.exists() else {}
    expanded_manifest_path = ROOT / "data" / "nso" / "raw" / "expanded" / "source_manifest.json"
    expanded_refresh = json.loads(expanded_manifest_path.read_text(encoding="utf-8")) if expanded_manifest_path.exists() else {}
    quarterly_download_path = data_path("quarterly_gdp_download_manifest.json")
    quarterly_refresh = json.loads(quarterly_download_path.read_text(encoding="utf-8")) if quarterly_download_path.exists() else {}
    retrieved_candidates = [value for value in [refresh.get("retrieved_at_utc"), expanded_refresh.get("retrieved_at_utc"), quarterly_refresh.get("retrieved_at_utc")] if value]
    latest_retrieved = max(retrieved_candidates) if retrieved_candidates else None
    lineage_path = data_path("auto_refresh_lineage.csv")
    latest_lineage_capture = None
    vintage_count = 0
    vintage_started_at = None
    if vintage_index_path.is_file():
        with vintage_index_path.open("r", encoding="utf-8-sig", newline="") as stream:
            vintage_rows = list(csv.DictReader(stream))
        vintage_count = len(vintage_rows)
        latest_vintage_capture = max((row.get("captured_at_utc", "") for row in vintage_rows), default="") or None
        if latest_vintage_capture and (latest_retrieved is None or latest_vintage_capture > latest_retrieved):
            latest_retrieved = latest_vintage_capture
        if vintage_info_path.is_file():
            vintage_info = json.loads(vintage_info_path.read_text(encoding="utf-8"))
            vintage_started_at = vintage_info.get("archive_started_at_utc")
    if lineage_path.is_file():
        with lineage_path.open("r", encoding="utf-8-sig", newline="") as stream:
            lineage_rows = list(csv.DictReader(stream))
        latest_lineage_capture = max(
            (row.get("retrieved_at_utc", "") for row in lineage_rows),
            default="",
        ) or None
        if latest_lineage_capture and (latest_retrieved is None or latest_lineage_capture > latest_retrieved):
            latest_retrieved = latest_lineage_capture
    version_id = f"gdp-{fingerprint[:12]}"
    archive_relative = f"data_versions/{version_id}.zip"
    archive_path = ROOT / archive_relative
    archive_path.parent.mkdir(parents=True, exist_ok=True)

    if not archive_path.exists():
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for item in content_files:
                archive.write(ROOT / item["path"], arcname=item["path"])

    manifest = {
        "version_id": version_id,
        "fingerprint_sha256": fingerprint,
        "created_utc": created,
        "retrieved_at_utc": latest_retrieved,
        "base_sources_retrieved_at_utc": refresh.get("retrieved_at_utc"),
        "expanded_sources_retrieved_at_utc": expanded_refresh.get("retrieved_at_utc"),
        "quarterly_gdp_source_retrieved_at_utc": quarterly_refresh.get("retrieved_at_utc"),
        "nso_release_sources_retrieved_at_utc": latest_lineage_capture,
        "data_cutoff": refresh.get("data_cutoff", {}),
        "archive": archive_relative.replace("\\", "/"),
        "files": content_files,
        "source_vintage_archive": {
            "index_path": vintage_index_path.relative_to(ROOT).as_posix() if vintage_index_path.is_file() else None,
            "indexed_source_versions": vintage_count,
            "archive_started_at_utc": vintage_started_at,
            "archive_manifest_path": vintage_info_path.relative_to(ROOT).as_posix() if vintage_info_path.is_file() else None,
            "payloads": "Trang NSO gốc được lưu bất biến theo SHA-256 trong data/source_vintages/nso; chỉ mục và manifest được đóng gói cùng snapshot.",
        },
        "vintage_scope": "Snapshot ghi nhận dữ liệu hệ thống đã thu thập; trang NSO gốc được lưu riêng theo hash và liên kết qua chỉ mục vintage.",
        "vintage_note": "Từ thời điểm bắt đầu lưu trữ, có thể truy xuất phiên bản NSO mà V-MEST đã quan sát trước một mốc thời gian. Các bản backfill phản ánh trạng thái hiện tại lúc nhập, không phải nội dung gốc ngày công bố; không thể khôi phục những phiên bản cũ chưa từng được lưu.",
        "versioning_note": "Một phiên bản mới được tạo khi nội dung tệp đầu vào trong snapshot thay đổi. Tệp ZIP giữ dữ liệu chuẩn hóa và workbook GDP quý gốc để truy vết, tái lập phân tích.",
    }
    history_manifest_path = ROOT / "data_versions" / f"{version_id}.json"
    if not history_manifest_path.exists():
        history_manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (ROOT / "data_version_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Data version: {version_id} ({len(files)} files) -> {archive_path}")


if __name__ == "__main__":
    main()
