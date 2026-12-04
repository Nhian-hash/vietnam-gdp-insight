"""Refresh NSO GDP-quarter and monthly macro releases from the official site.

Only explicitly published figures are ingested. Parsing is fail-closed: an
unknown page layout or missing indicator stops the scheduled workflow before
it can create a snapshot or trigger deployment.
"""
from __future__ import annotations

import calendar
import csv
import hashlib
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_paths import data_path
from source_vintages import capture_source_vintage

MONTHLY_ARCHIVE = "https://www.nso.gov.vn/bao-cao-tinh-hinh-kinh-te-xa-hoi-hang-thang/"
QUARTERLY_ARCHIVE = "https://www.nso.gov.vn/tai-khoan-quoc-gia/thong-cao-bao-chi/"
USER_AGENT = "Mozilla/5.0 (compatible; V-MEST-data-refresh/1.0)"
MONTH_NAMES = {
    "mot": 1, "hai": 2, "ba": 3, "tu": 4, "nam": 5, "sau": 6,
    "bay": 7, "tam": 8, "chin": 9, "muoi": 10,
    "muoi mot": 11, "muoi hai": 12,
}
QUARTERS = {"i": 1, "ii": 2, "iii": 3, "iv": 4}


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str]] = []
        self.paragraphs: list[str] = []
        self._anchor: tuple[str, list[str]] | None = None
        self._paragraph: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = dict(attrs)
        if tag == "a":
            self._anchor = (attrs_map.get("href") or "", [])
        elif tag == "p":
            self._paragraph = []

    def handle_data(self, data: str) -> None:
        if self._anchor is not None:
            self._anchor[1].append(data)
        if self._paragraph is not None:
            self._paragraph.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._anchor is not None:
            href, parts = self._anchor
            self.links.append((href, " ".join(parts)))
            self._anchor = None
        elif tag == "p" and self._paragraph is not None:
            text = " ".join(self._paragraph).strip()
            if text:
                self.paragraphs.append(text)
            self._paragraph = None


def fetch(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=60) as response:
        if response.status != 200:
            raise RuntimeError(f"NSO returned HTTP {response.status}: {url}")
        content = response.read()
    if len(content) < 5_000:
        raise RuntimeError(f"NSO page is unexpectedly small ({len(content)} bytes): {url}")
    return content


def page(
    url: str,
    *,
    vintage_dataset: str = "",
    vintage_period: str = "",
    vintage_title: str = "",
    capture_type: str = "scheduled_retrieval",
) -> tuple[str, PageParser]:
    raw = fetch(url)
    if vintage_dataset and vintage_period:
        publication = re.search(r"ngay dang\s*:?\s*(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(20\d{2})", norm(vintage_title))
        published_on = ""
        if publication:
            published_on = f"{int(publication.group(3)):04d}-{int(publication.group(2)):02d}-{int(publication.group(1)):02d}"
        capture_source_vintage(
            dataset=vintage_dataset,
            period=vintage_period,
            source_url=url,
            raw=raw,
            published_on=published_on,
            capture_type=capture_type,
        )
    parser = PageParser()
    parser.feed(raw.decode("utf-8", errors="replace"))
    if not parser.paragraphs:
        raise RuntimeError(f"NSO page has no readable paragraphs: {url}")
    # Hash the exact source response bytes so lineage identifies the retrieved
    # document vintage, rather than only its normalized paragraph text.
    digest = hashlib.sha256(raw).hexdigest()
    return digest, parser


def norm(text: str) -> str:
    value = unicodedata.normalize("NFKD", text.lower())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = value.replace("đ", "d")
    return re.sub(r"\s+", " ", value).strip()


def number(value: str) -> float:
    value = value.strip().replace(" ", "")
    if "," in value and "." in value:
        value = value.replace(".", "").replace(",", ".")
    elif "," in value:
        value = value.replace(",", ".")
    return float(value)


def monthly_releases() -> list[tuple[str, str, str]]:
    _, archive = page(MONTHLY_ARCHIVE)
    candidates: dict[str, tuple[str, str, str]] = {}
    for href, title in archive.links:
        text, url = norm(title), href.strip()
        if not url.startswith("https://www.nso.gov.vn/"):
            continue
        if not re.search(r"bao cao tinh hinh kinh te.{0,6}xa hoi thang", text):
            continue
        if re.search(r"\bquy\s*(?:iv|iii|ii|i)\b", text):
            continue
        reference = re.search(r"ky tham chieu\s*:?\s*(0?[1-9]|1[0-2])\s*/\s*(20\d{2})", text)
        if reference:
            month, year = map(int, reference.groups())
            period = f"{year:04d}-{month:02d}"
            candidates[period] = (period, url, title)
    if not candidates:
        raise RuntimeError("NSO monthly archive has no report with an explicit reference month")
    return [candidates[key] for key in sorted(candidates)]


def latest_quarterly_release() -> tuple[int, str, str]:
    _, archive = page(QUARTERLY_ARCHIVE)
    candidates: list[tuple[str, int, str, str]] = []
    for href, title in archive.links:
        text, url = norm(title), href.strip()
        if not url.startswith("https://www.nso.gov.vn/"):
            continue
        if "thong cao bao chi" not in text or not re.search(r"kinh te.{0,6}xa hoi", text):
            continue
        date_match = re.search(r"/(20\d{2})/(\d{2})/", url)
        year_match = re.search(r"\b(20\d{2})\b", text)
        quarter_match = re.search(r"quy\s*(iv|iii|ii|i)\b", text)
        if not date_match or not year_match or not quarter_match:
            continue
        year = int(year_match.group(1))
        quarter = QUARTERS[quarter_match.group(1)]
        candidates.append((f"{date_match.group(1)}-{date_match.group(2)}", year, url, title))
    if not candidates:
        raise RuntimeError("NSO national accounts archive has no quarterly GDP release")
    _, year, url, title = max(candidates, key=lambda row: row[0])
    return year, url, " ".join(title.split())


def find_one(pattern: str, paragraphs: list[str], label: str) -> re.Match[str]:
    matches = [match for text in paragraphs if (match := re.search(pattern, norm(text), re.I))]
    distinct = {match.group(1) for match in matches}
    if len(distinct) != 1:
        raise RuntimeError(f"Cannot identify one official NSO value for {label}; found {len(distinct)} distinct values across {len(matches)} text matches")
    return matches[0]


def parse_monthly(paragraphs: list[str], period: str) -> dict[str, float | int]:
    year, month = map(int, period.split("-"))
    export = find_one(r"(?:kim ngach\s+)?xuat khau hang hoa thang\b[^.]{0,180}?\bdat\s+([\d.,]+)\s*ty usd", paragraphs, "monthly exports")
    # The NSO release first reports total exports + imports, then gives the
    # import-only amount in a separate paragraph. Exclude the combined total
    # so it cannot be mistaken for the import series.
    imports = find_one(r"(?<!xuat, )(?:kim ngach\s+)?nhap khau hang hoa(?:\s+thang\s+[^ ]+)?[^.]{0,180}?\bdat\s+([\d.,]+)\s*ty usd[^.]{0,100}?(?:so voi thang truoc|thang truoc)", paragraphs, "monthly imports")
    retail = find_one(
        r"tong muc ban le hang hoa va doanh thu dich vu tieu dung theo gia hien hanh thang\b[^.]{0,220}?\buoc dat\s+([\d.,]+)\s*nghin ty dong[^.]{0,180}?tang\s+([\d.,]+)%\s+so voi cung ky nam truoc",
        paragraphs, "monthly retail sales",
    )
    retail_real = find_one(r"tinh chung.{0,400}?neu loai tru yeu to gia tang\s+([\d.,]+)%", paragraphs, "cumulative real retail growth")
    iip = find_one(
        r"chi so san xuat cong nghiep\s*\(iip\)\s*(?:thang\s+[^ ]+\s*)?(?:uoc(?: tinh)?\s*)?tang\s+([\d.,]+)%\s+so voi thang truoc va tang\s+([\d.,]+)%\s+so voi cung ky nam truoc",
        paragraphs, "monthly IIP growth",
    )
    iip_cumulative = find_one(
        r"tinh chung\s+[^.]{0,60}?\bchi so iip tang\s+([\d.,]+)%\s+so voi cung ky nam truoc",
        paragraphs, "cumulative IIP growth",
    )
    fdi_registered = find_one(
        r"tong von dau tu nuoc ngoai dang ky vao viet nam\b[^.]{0,260}?\bdat\s+([\d.,]+)\s*ty usd,\s*tang\s+([\d.,]+)%",
        paragraphs, "cumulative FDI registered",
    )
    fdi_implemented = find_one(
        r"von dau tu truc tiep nuoc ngoai thuc hien tai viet nam\b[^.]{0,220}?\buoc dat\s+([\d.,]+)\s*ty usd,\s*tang\s+([\d.,]+)%",
        paragraphs, "cumulative FDI implemented",
    )
    values: dict[str, float | int] = {
        "year": year, "month": month,
        "export_usd": number(export.group(1)) * 1_000_000_000,
        "import_usd": number(imports.group(1)) * 1_000_000_000,
        "retail_vnd": number(retail.group(1)) * 1_000_000_000_000,
        "retail_nominal_yoy_pct": number(retail.group(2)),
        "retail_real_cumulative_yoy_pct": number(retail_real.group(1)),
        "iip_mom_pct": number(iip.group(1)), "iip_yoy_pct": number(iip.group(2)),
        "iip_ytd_yoy_pct": number(iip_cumulative.group(1)),
        "fdi_registered_usd": number(fdi_registered.group(1)) * 1_000_000_000,
        "fdi_registered_yoy_pct": number(fdi_registered.group(2)),
        "fdi_implemented_usd": number(fdi_implemented.group(1)) * 1_000_000_000,
        "fdi_implemented_yoy_pct": number(fdi_implemented.group(2)),
    }
    for key in ("export_usd", "import_usd", "retail_vnd", "fdi_registered_usd", "fdi_implemented_usd"):
        if values[key] <= 0:
            raise RuntimeError(f"Official NSO {key} is not positive for {period}")
    for key in ("iip_mom_pct", "iip_yoy_pct", "iip_ytd_yoy_pct", "retail_nominal_yoy_pct", "retail_real_cumulative_yoy_pct"):
        if not -50 <= values[key] <= 100:
            raise RuntimeError(f"Official NSO {key} is outside the broad validity range for {period}")
    return values


def parse_quarterly(paragraphs: list[str], report_year: int) -> dict[str, float]:
    rates: dict[str, set[float]] = {}
    patterns = (
        r"\bgdp\)?\s+quy\s*(iv|iii|ii|i)(?:\s*/\s*(20\d{2}))?\s*(?:uoc(?: tinh)?\s*)?tang\s+([\d.,]+)%",
        r"muc tang\s+([\d.,]+)%(?:\s*\[\d+\])?\s+cua quy\s*(iv|iii|ii|i)",
        r"muc tang\s+([\d.,]+)%(?:\s*\[\d+\])?\s+cua quy\s*(iv|iii|ii|i)\s+va\s+([\d.,]+)%(?:\s*\[\d+\])?\s+cua quy\s*(iv|iii|ii|i)",
    )
    for paragraph in paragraphs:
        text = norm(paragraph)
        if "gdp" not in text or "quy" not in text:
            continue
        for match in re.finditer(patterns[0], text, re.I):
            quarter_name, year_text = match.group(1).lower(), match.group(2)
            year = int(year_text or report_year)
            if year == report_year:
                key = f"{year:04d}-Q{QUARTERS[quarter_name]}"
                rates.setdefault(key, set()).add(number(match.group(3)))
        for match in re.finditer(patterns[1], text, re.I):
            key = f"{report_year:04d}-Q{QUARTERS[match.group(2).lower()]}"
            rates.setdefault(key, set()).add(number(match.group(1)))
        for match in re.finditer(patterns[2], text, re.I):
            for value_group, quarter_group in ((1, 2), (3, 4)):
                key = f"{report_year:04d}-Q{QUARTERS[match.group(quarter_group).lower()]}"
                rates.setdefault(key, set()).add(number(match.group(value_group)))
    result: dict[str, float] = {}
    for period, values in rates.items():
        if len(values) != 1:
            raise RuntimeError(f"NSO release has conflicting GDP growth rates for {period}: {sorted(values)}")
        value = next(iter(values))
        if not 0 < value < 30:
            raise RuntimeError(f"NSO quarterly GDP growth is outside the plausibility range at {period}: {value}")
        result[period] = value
    if not result:
        raise RuntimeError(f"Could not parse quarterly GDP growth from official NSO release for {report_year}")
    return result


def read_rows(name: str) -> tuple[list[str], list[dict[str, str]]]:
    with data_path(name).open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        return list(reader.fieldnames or []), list(reader)


def bootstrap_canonical(name: str, legacy_name: str) -> None:
    """Copy a legacy year-specific series once into its year-neutral series."""
    if data_path(name).exists():
        return
    try:
        header, rows = read_rows(legacy_name)
    except FileNotFoundError:
        return
    write_rows(name, header, rows)


def write_rows(name: str, header: list[str], rows: list[dict[str, str]]) -> None:
    path = data_path(name, for_write=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=header, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def upsert(name: str, key: str, values: dict[str, object]) -> None:
    try:
        header, rows = read_rows(name)
    except FileNotFoundError:
        header, rows = list(values), []
    for column in values:
        if column not in header:
            header.append(column)
    target = str(values[key])
    row = next((item for item in rows if str(item.get(key, "")) == target), None)
    if row is None:
        row = {column: "" for column in header}
        rows.append(row)
    row.update({column: str(value) if value is not None else "" for column, value in values.items()})
    rows.sort(key=lambda item: str(item.get(key, "")))
    write_rows(name, header, rows)


def append_lineage(records: list[dict[str, str]]) -> None:
    name = "auto_refresh_lineage.csv"
    try:
        header, old = read_rows(name)
    except FileNotFoundError:
        header, old = ["dataset", "period", "source_url", "source_sha256", "retrieved_at_utc"], []
    for column in ("dataset", "period", "source_url", "source_sha256", "retrieved_at_utc"):
        if column not in header:
            header.append(column)
    # Keep previous hashes if an official source corrects an existing period.
    by_key = {(row.get("dataset", ""), row.get("period", ""), row.get("source_sha256", "")): row for row in old}
    for record in records:
        by_key.setdefault((record["dataset"], record["period"], record["source_sha256"]), record)
    write_rows(name, header, sorted(by_key.values(), key=lambda row: (row["dataset"], row["period"], row.get("retrieved_at_utc", ""))))


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    releases = monthly_releases()
    trade_file = "du_lieu_xuat_nhap_khau_thang.csv"
    retail_file = "du_lieu_ban_le_tieu_dung_thang.csv"
    fdi_file = "du_lieu_fdi_luy_ke.csv"
    bootstrap_canonical(trade_file, "du_lieu_xuat_nhap_khau_thang_2026.csv")
    bootstrap_canonical(retail_file, "du_lieu_ban_le_tieu_dung_thang_2026.csv")
    bootstrap_canonical(fdi_file, "du_lieu_fdi_luy_ke_2026.csv")
    # Re-read the latest two releases on every run: the newest release may
    # revise the previous month as well as publish a new observation.
    selected_releases = releases[-2:]
    monthly_lineage: list[dict[str, str]] = []
    for monthly_period, monthly_url, monthly_title in selected_releases:
        monthly_hash, monthly_page = page(
            monthly_url,
            vintage_dataset="nso_monthly_economic_release",
            vintage_period=monthly_period,
            vintage_title=monthly_title,
        )
        monthly_values = parse_monthly(monthly_page.paragraphs, monthly_period)
        year, month = int(monthly_values["year"]), int(monthly_values["month"])
        stamp = f"{year:04d}-{month:02d}-01"
        cumulative_stamp = f"{year:04d}-{month:02d}-{calendar.monthrange(year, month)[1]:02d}"
        upsert(trade_file, "thoi_gian", {
            "thoi_gian": stamp,
            "kim_ngach_xuat_khau_usd": f"{monthly_values['export_usd']:.3f}",
            "kim_ngach_nhap_khau_usd": f"{monthly_values['import_usd']:.3f}",
            "can_can_thuong_mai_usd": f"{monthly_values['export_usd'] - monthly_values['import_usd']:.3f}",
            "tan_suat": "thang", "trang_thai": "so_bo",
            "don_vi_nguon": "ty_USD_tu_thong_cao_NSO_quy_doi_USD", "nguon": monthly_url,
        })
        upsert(retail_file, "thoi_gian", {
            "thoi_gian": stamp,
            "tong_muc_ban_le_vnd": f"{monthly_values['retail_vnd']:.3f}",
            "tang_truong_danh_nghia_yoy_pct": f"{monthly_values['retail_nominal_yoy_pct']:.6f}",
            "tang_truong_thuc_yoy_luy_ke_pct": f"{monthly_values['retail_real_cumulative_yoy_pct']:.6f}",
            "tan_suat": "thang", "trang_thai": "uoc_tinh_chinh_thuc", "nguon": monthly_url,
        })
        upsert(fdi_file, "thoi_gian", {
            "thoi_gian": cumulative_stamp, "nam": year, "ky_bao_cao": f"{month}_thang",
            "von_fdi_dang_ky_tong_hop_usd": f"{monthly_values['fdi_registered_usd']:.3f}",
            "von_fdi_thuc_hien_luy_ke_usd": f"{monthly_values['fdi_implemented_usd']:.3f}",
            "tang_truong_dang_ky_yoy_pct": f"{monthly_values['fdi_registered_yoy_pct']:.6f}",
            "tang_truong_thuc_hien_yoy_pct": f"{monthly_values['fdi_implemented_yoy_pct']:.6f}",
            "trang_thai": "uoc_tinh_luy_ke_chinh_thuc",
            "dinh_nghia": "Đăng ký gồm cấp mới + điều chỉnh + góp vốn/mua cổ phần; giải ngân lũy kế",
            "nguon": monthly_url,
        })
        upsert("du_lieu_san_xuat_iip_tang_truong_thang.csv", "thoi_gian", {
            "thoi_gian": stamp,
            "tang_truong_mom_pct": f"{monthly_values['iip_mom_pct']:.6f}",
            "tang_truong_yoy_pct": f"{monthly_values['iip_yoy_pct']:.6f}",
            "tang_truong_luy_ke_yoy_pct": f"{monthly_values['iip_ytd_yoy_pct']:.6f}",
            "trang_thai": "uoc_tinh_chinh_thuc", "nguon": monthly_url,
        })
        for dataset in (
            trade_file,
            retail_file,
            fdi_file,
            "du_lieu_san_xuat_iip_tang_truong_thang.csv",
        ):
            monthly_lineage.append({"dataset": dataset, "period": monthly_period, "source_url": monthly_url, "source_sha256": monthly_hash})

    quarterly_year, quarterly_url, quarterly_title = latest_quarterly_release()
    quarter_name = re.search(r"quy\s*(iv|iii|ii|i)\b", norm(quarterly_title))
    quarter_number = {"i": 1, "ii": 2, "iii": 3, "iv": 4}.get(quarter_name.group(1)) if quarter_name else None
    quarter_period = f"{quarterly_year}-Q{quarter_number}" if quarter_number else f"{quarterly_year}-latest"
    quarterly_hash, quarterly_page = page(
        quarterly_url,
        vintage_dataset="nso_quarterly_gdp_release",
        vintage_period=quarter_period,
        vintage_title=quarterly_title,
    )
    quarterly_rates = parse_quarterly(quarterly_page.paragraphs, quarterly_year)

    lineage: list[dict[str, str]] = list(monthly_lineage)
    for period in quarterly_rates:
        year_text, q_text = period.split("-Q")
        upsert("du_lieu_tang_truong_gdp_quy.csv", "thoi_gian", {
            "nam": int(year_text), "quy": f"Q{q_text}", "thoi_gian": period,
            "tang_truong_gdp_so_voi_cung_ky_pct": f"{quarterly_rates[period]:.6f}",
            "trang_thai": "uoc_tinh_chinh_thuc", "nguon": quarterly_url,
        })
        lineage.append({"dataset": "du_lieu_tang_truong_gdp_quy.csv", "period": period, "source_url": quarterly_url, "source_sha256": quarterly_hash})
    retrieved_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    for record in lineage:
        record["retrieved_at_utc"] = retrieved_at
    append_lineage(lineage)

    manifest_path = ROOT / "refresh_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    _, refreshed_trade = read_rows(trade_file)
    all_trade_periods = [str(row.get("thoi_gian", ""))[:7] for row in refreshed_trade if row.get("thoi_gian")]
    latest_monthly_period = max(all_trade_periods)
    manifest["retrieved_at_utc"] = retrieved_at
    manifest.setdefault("data_cutoff", {}).update({
        "quarterly_gdp_growth": max(quarterly_rates), "trade_monthly": latest_monthly_period,
        "retail_monthly": latest_monthly_period, "iip_growth_monthly": latest_monthly_period,
        "fdi_latest": latest_monthly_period,
    })
    manifest.setdefault("sources", {}).update({
        "nso_quarterly_gdp_growth_latest": quarterly_url,
        "nso_monthly_economic_release_latest": monthly_url,
    })
    manifest.setdefault("notes", {}).update({
        "quarterly_gdp_growth": "Tăng trưởng GDP quý so với cùng kỳ theo thông cáo NSO; không phải mức GDP quý.",
        "monthly_trade_retail_fdi": "Giá trị tháng/lũy kế được trích từ thông cáo NSO; mỗi dòng mới giữ URL nguồn.",
        "monthly_iip_growth": "Tốc độ IIP tháng và lũy kế được công bố trong thông cáo; tách khỏi mức IIP gốc 2015=100.",
    })
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    status_header, status_rows = read_rows("trang_thai_du_lieu.csv")
    status_by_file = {row.get("tep", ""): row for row in status_rows}
    def coverage(name: str, column: str) -> str:
        _, rows = read_rows(name)
        values = sorted({str(row.get(column, ""))[:7] for row in rows if row.get(column)})
        return f"{values[0]}..{values[-1]}" if values else "Chưa có kỳ"

    updates = {
        "du_lieu_tang_truong_gdp_quy.csv": ("..".join([min(quarterly_rates), max(quarterly_rates)]), "Tăng trưởng GDP quý theo cùng kỳ từ thông cáo NSO; không phải mức GDP."),
        trade_file: (f"{min(all_trade_periods)}..{max(all_trade_periods)}", "Xuất nhập khẩu tháng sơ bộ; các tháng mới lấy từ thông cáo NSO."),
        retail_file: (f"{min(all_trade_periods)}..{max(all_trade_periods)}", "Bán lẻ tháng; tăng trưởng thực là lũy kế theo kỳ công bố NSO."),
        fdi_file: (coverage(fdi_file, "thoi_gian"), "FDI đăng ký tổng hợp và thực hiện lũy kế theo thông cáo NSO; định nghĩa được giữ riêng khỏi chuỗi năm."),
        "du_lieu_san_xuat_iip_tang_truong_thang.csv": (coverage("du_lieu_san_xuat_iip_tang_truong_thang.csv", "thoi_gian"), "Tốc độ IIP tháng/lũy kế theo thông cáo; không suy thành mức chỉ số."),
    }
    for file_name, (coverage, note) in updates.items():
        status_by_file[file_name] = {"tep": file_name, "dong_moc_du_lieu": coverage, "ghi_chu": note}
    write_rows("trang_thai_du_lieu.csv", status_header, list(status_by_file.values()))

    print(f"NSO monthly reports refreshed through {latest_monthly_period}; processed {len(selected_releases)} new, missing, or latest release(s).")
    print(f"NSO quarterly release ({quarterly_title[:90]}): {len(quarterly_rates)} quarter growth observations refreshed.")


if __name__ == "__main__":
    main()
