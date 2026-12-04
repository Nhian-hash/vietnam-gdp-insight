"""Backfill observed monthly macro indicators from NSO's archived releases.

This is a separate input-building step for the experimental GDP nowcast branch.
It does not alter the dashboard's existing source files or forecast artifacts.
Reported monthly observations are kept separate from cumulative values; missing
observations remain missing and are never interpolated.
"""
from __future__ import annotations

import concurrent.futures
import csv
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_paths import data_path
from source_vintages import capture_source_vintage
from refresh_nso_official import (
    MONTHLY_ARCHIVE,
    QUARTERLY_ARCHIVE,
    USER_AGENT,
    PageParser,
    norm,
    number,
)

START_YEAR = 2010
# The archive backfill follows the calendar year automatically so a fresh
# checkout can include newly published months without a code edit.
END_YEAR = datetime.now(timezone.utc).year
MAX_ARCHIVE_PAGES = 60
MAX_WORKERS = 5
MONTH_WORDS = {
    "mot": 1, "hai": 2, "ba": 3, "tu": 4, "nam": 5, "sau": 6,
    "bay": 7, "tam": 8, "chin": 9, "muoi": 10,
    "muoi mot": 11, "muoi hai": 12,
}
MONTH_PATTERN = {
    1: r"(?:0?1|mot)", 2: r"(?:0?2|hai)", 3: r"(?:0?3|ba)",
    4: r"(?:0?4|tu)", 5: r"(?:0?5|nam)", 6: r"(?:0?6|sau)",
    7: r"(?:0?7|bay)", 8: r"(?:0?8|tam)", 9: r"(?:0?9|chin)",
    10: r"(?:10|muoi)", 11: r"(?:11|muoi\s+mot)",
    12: r"(?:12|muoi\s+hai)",
}
CSV_NAME = "nowcast_monthly_inputs.csv"
MANIFEST_NAME = "nowcast_monthly_inputs_manifest.json"


def fetch(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": USER_AGENT})
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            with urlopen(request, timeout=45) as response:
                if response.status != 200:
                    raise RuntimeError(f"NSO returned HTTP {response.status}: {url}")
                raw = response.read()
            if len(raw) < 5_000:
                raise RuntimeError(f"NSO response is unexpectedly small ({len(raw)} bytes): {url}")
            return raw
        except Exception as exc:  # retry transient archive/network errors
            last_error = exc
            if attempt < 2:
                time.sleep(0.5 * (attempt + 1))
    assert last_error is not None
    raise last_error


def archive_page(base_url: str, page_number: int) -> tuple[bytes, PageParser]:
    url = base_url if page_number == 1 else f"{base_url}?paged={page_number}"
    raw = fetch(url)
    parser = PageParser()
    parser.feed(raw.decode("utf-8", errors="replace"))
    return raw, parser


def archive_page_count(base_url: str) -> int:
    _, parser = archive_page(base_url, 1)
    pages = [1]
    for href, _ in parser.links:
        match = re.search(r"[?&]paged=(\d+)", href)
        if match:
            pages.append(int(match.group(1)))
    count = max(pages)
    if count > MAX_ARCHIVE_PAGES:
        raise RuntimeError(f"Unexpected NSO archive pagination: {count} pages")
    return count


def parse_release_period(title: str) -> tuple[int, int, str] | None:
    """Return observation year/month and published date shown in the archive."""
    text = norm(title)
    reference = re.search(r"ky tham chieu\s*:?\s*(0?[1-9]|1[0-2])\s*/\s*(20\d{2})", text)
    publication = re.search(
        r"ngay dang\s*:?\s*(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(20\d{2})", text
    )
    publication_date = ""
    if publication:
        publication_date = (
            f"{int(publication.group(3)):04d}-{int(publication.group(2)):02d}-"
            f"{int(publication.group(1)):02d}"
        )

    period_text = text.split("ngay dang", 1)[0]
    if reference:
        year, month = int(reference.group(2)), int(reference.group(1))
    else:
        year_match = re.search(r"nam\s+(20\d{2})\b", period_text)
        if not year_match:
            year_match = re.search(r"\b(20\d{2})\b", period_text)
        if not year_match:
            return None
        year = int(year_match.group(1))

        quarter = re.search(r"quy\s*(iv|iii|ii|i)\b", period_text)
        month_match = re.search(
            r"thang\s+(muoi\s+mot|muoi\s+hai|muoi|chin|tam|bay|sau|nam|tu|ba|hai|mot|0?[1-9]|1[0-2])\b",
            period_text,
        )
        if month_match:
            token = month_match.group(1)
            month = MONTH_WORDS.get(token, int(token) if token.isdigit() else 0)
        elif quarter:
            month = {"i": 3, "ii": 6, "iii": 9, "iv": 12}[quarter.group(1)]
        else:
            cumulative_month = re.search(
                r"\b(sau|6|chin|9|muoi mot|11)\s+thang\s+(?:dau|nam|va|trong)",
                period_text,
            )
            if not cumulative_month:
                return None
            token = cumulative_month.group(1)
            month = MONTH_WORDS.get(token, int(token) if token.isdigit() else 0)

    if not (START_YEAR <= year <= END_YEAR and 1 <= month <= 12):
        return None
    return year, month, publication_date


def archive_releases(base_url: str, source_type: str) -> list[dict[str, str | int]]:
    page_count = archive_page_count(base_url)
    page_numbers = range(1, page_count + 1)
    releases: list[dict[str, str | int]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        pages = pool.map(lambda number_: archive_page(base_url, number_), page_numbers)
        for _, parser in pages:
            for href, title in parser.links:
                url = href.strip()
                text = norm(title)
                if not url.startswith("https://www.nso.gov.vn/"):
                    continue
                if source_type == "monthly" and "bao cao tinh hinh kinh te" not in text:
                    continue
                if source_type == "quarterly" and (
                    "thong cao bao chi" not in text or "kinh te" not in text
                ):
                    continue
                period = parse_release_period(title)
                if not period:
                    continue
                year, month, published_on = period
                releases.append({
                    "year": year, "month": month, "period": f"{year:04d}-{month:02d}",
                    "published_on": published_on, "source_url": url,
                    "source_type": source_type, "source_title": " ".join(title.split()),
                })
    return releases


def signed_yoy_rate(text: str) -> float | None:
    rate = re.search(
        r"\b(tang|giam|increased|decreased|rose|fell)\s+([\d.,]+)\s*%\s*"
        r"(?:so voi cung ky nam (?:truoc|20\d{2})|compared to (?:the )?same period last year)",
        text,
    )
    if not rate:
        return None
    value = number(rate.group(2))
    return -value if rate.group(1) in {"giam", "decreased", "fell"} else value


def amount_after_period(text: str, currency: str) -> float | None:
    match = re.search(
        r"(?:(?:uoc(?: tinh)?|so bo)\s*)?(?:dat|duoc|reached|estimated at|estimated to reach)\s+"
        r"(?:gan\s+)?([\d.,]+)\s*(ty|trieu|nghin\s+ty|nghin|billion|million)\s*(?:usd|dong|vnd)",
        text,
    )
    if not match:
        return None
    value = number(match.group(1))
    unit = re.sub(r"\s+", " ", match.group(2))
    scale = (
        {"ty": 1e9, "trieu": 1e6, "billion": 1e9, "million": 1e6}
        if currency == "usd"
        else {"nghin ty": 1e12, "ty": 1e9, "trieu": 1e6, "nghin": 1e3,
              "billion": 1e9, "million": 1e6}
    ).get(unit)
    return value * scale if scale else None


def monthly_trade_value(paragraphs: list[str], month: int, direction: str) -> float | None:
    """Read a month-specific export/import amount, never a combined/YTD total."""
    pattern = re.compile(
        rf"^\s*(?:[+\-–]\s*)?(?:kim ngach\s+)?{direction}\s+khau hang hoa thang\s+"
        rf"{MONTH_PATTERN[month]}(?:\s*/\s*20\d{{2}}|\s+nam\s+20\d{{2}})?"
        rf"[^.]*?\bdat\s+([\d.,]+)\s*ty\s+usd",
        re.I,
    )
    matches = [number(match.group(1)) * 1_000_000_000
               for paragraph in paragraphs
               if (match := pattern.search(norm(paragraph)))]
    distinct = {round(value, 3) for value in matches}
    if len(distinct) > 1:
        raise RuntimeError(f"Conflicting monthly {direction} amounts for month {month}: {sorted(distinct)}")
    return matches[0] if matches else None


def extract_monthly_features(release: dict[str, str | int]) -> tuple[dict[str, float | None], str]:
    source_url = str(release["source_url"])
    raw = fetch(source_url)
    source_type = str(release.get("source_type", "monthly"))
    year, month = int(release["year"]), int(release["month"])
    if source_type == "quarterly":
        quarter = (month - 1) // 3 + 1
        dataset = "nso_quarterly_gdp_release"
        source_period = f"{year:04d}-Q{quarter}"
    else:
        dataset = "nso_monthly_economic_release"
        source_period = str(release.get("period", f"{year:04d}-{month:02d}"))
    capture_source_vintage(
        dataset=dataset,
        period=source_period,
        source_url=source_url,
        raw=raw,
        published_on=str(release.get("published_on", "")),
        capture_type=str(release.get("capture_type", "current_state_backfill")),
    )
    parser = PageParser()
    parser.feed(raw.decode("utf-8", errors="replace"))
    month_matcher = re.compile(
        rf"\bthang\s+{MONTH_PATTERN[month]}(?:\s*/\s*{year}|\s+nam\s+{year})?"
    )
    values: dict[str, float | None] = {
        "iip_yoy_pct": None, "cpi_yoy_pct": None, "retail_yoy_pct": None,
        "retail_current_vnd": None, "exports_usd": None, "imports_usd": None,
    }
    for paragraph in parser.paragraphs:
        text = norm(paragraph)
        match = month_matcher.search(text)
        if not match:
            continue
        current = text[match.start():]
        cumulative = re.search(r"\b(?:tinh chung|generally|cumulative)\b", current)
        if cumulative:
            current = current[:cumulative.start()]

        if values["iip_yoy_pct"] is None and any(term in text for term in ("iip", "chi so san xuat cong nghiep")):
            values["iip_yoy_pct"] = signed_yoy_rate(current)
        if values["cpi_yoy_pct"] is None and any(term in text for term in ("cpi", "chi so gia tieu dung")):
            values["cpi_yoy_pct"] = signed_yoy_rate(current)
        if values["retail_yoy_pct"] is None and any(term in text for term in ("ban le", "retail sales")):
            values["retail_yoy_pct"] = signed_yoy_rate(current)
            values["retail_current_vnd"] = amount_after_period(current, "vnd")


    # Trade paragraphs often present the combined turnover before separate
    # export/import subtotals. Anchor each value to its own item heading so the
    # combined or year-to-date figure can never be mistaken for a monthly flow.
    values["exports_usd"] = monthly_trade_value(parser.paragraphs, month, "xuat")
    values["imports_usd"] = monthly_trade_value(parser.paragraphs, month, "nhap")

    return values, hashlib.sha256(raw).hexdigest()


def select_release_candidates(releases: list[dict[str, str | int]]) -> list[dict[str, str | int]]:
    grouped: dict[str, list[dict[str, str | int]]] = {}
    for release in releases:
        grouped.setdefault(str(release["period"]), []).append(release)

    selected = []
    for period, candidates in grouped.items():
        # Quarter-end publications are the primary source for March, June,
        # September and December. The other archive remains a fallback if it
        # has the only usable report for a period.
        month = int(period[-2:])
        preferred = "quarterly" if month in (3, 6, 9, 12) else "monthly"
        candidates.sort(key=lambda item: (
            item["source_type"] != preferred,
            not bool(item["published_on"]),
            str(item["source_url"]),
        ))
        selected.append(candidates[0])
    return sorted(selected, key=lambda item: str(item["period"]))


def main() -> None:
    releases = archive_releases(MONTHLY_ARCHIVE, "monthly")
    releases += archive_releases(QUARTERLY_ARCHIVE, "quarterly")
    selected = select_release_candidates(releases)
    if not selected:
        raise RuntimeError("No official NSO monthly/quarterly releases found for the target period")

    rows: list[dict[str, object]] = []
    failures: list[dict[str, str]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(extract_monthly_features, release): release for release in selected}
        for future in concurrent.futures.as_completed(futures):
            release = futures[future]
            try:
                values, digest = future.result()
            except Exception as exc:
                failures.append({"period": str(release["period"]), "url": str(release["source_url"]), "error": str(exc)})
                continue
            row: dict[str, object] = {
                "period": release["period"], "year": release["year"], "month": release["month"],
                "published_on": release["published_on"], "source_type": release["source_type"],
                "source_url": release["source_url"], "source_title": release["source_title"],
                **values, "source_sha256": digest,
            }
            rows.append(row)

    extracted = {str(row["period"]): row for row in rows}
    if not extracted:
        raise RuntimeError(f"All NSO report downloads failed: {failures[:3]}")

    # Include explicit blank rows for months missing from the archives. This
    # makes gaps visible to coverage checks instead of silently shortening
    # the monthly calendar.
    latest_period = max(extracted)
    latest_year, latest_month = map(int, latest_period.split("-"))
    rows = []
    for year in range(START_YEAR, latest_year + 1):
        last_month = latest_month if year == latest_year else 12
        for month in range(1, last_month + 1):
            period = f"{year:04d}-{month:02d}"
            row = extracted.get(period)
            if row is None:
                row = {
                    "period": period, "year": year, "month": month,
                    "published_on": "", "source_type": "", "source_url": "",
                    "source_title": "", "source_status": "missing_archive_release",
                    "iip_yoy_pct": None, "cpi_yoy_pct": None,
                    "retail_yoy_pct": None, "retail_current_vnd": None,
                    "exports_usd": None, "imports_usd": None, "source_sha256": "",
                }
            else:
                row["source_status"] = "published_release"
            rows.append(row)

    retrieved_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    fields = [
        "period", "year", "month", "published_on", "source_type", "source_url", "source_title", "source_status",
        "iip_yoy_pct", "cpi_yoy_pct", "retail_yoy_pct", "retail_current_vnd",
        "exports_usd", "imports_usd", "source_sha256", "retrieved_at_utc",
    ]
    output = data_path(CSV_NAME, for_write=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            row["retrieved_at_utc"] = retrieved_at
            writer.writerow(row)

    coverage = {
        column: sum(row.get(column) not in (None, "") for row in rows)
        for column in ("iip_yoy_pct", "cpi_yoy_pct", "retail_yoy_pct", "retail_current_vnd", "exports_usd", "imports_usd")
    }
    manifest = {
        "dataset": CSV_NAME,
        "target_period": {"start_year": START_YEAR, "end_year": END_YEAR},
        "observations": len(rows),
        "months_with_source_release": sum(row["source_status"] == "published_release" for row in rows),
        "months_missing_archive_release": [row["period"] for row in rows if row["source_status"] != "published_release"],
        "period_start": rows[0]["period"],
        "period_end": rows[-1]["period"],
        "coverage_by_variable": coverage,
        "release_dates_available": sum(bool(row["published_on"]) for row in rows),
        "download_failures": failures,
        "sources": {"monthly_archive": MONTHLY_ARCHIVE, "quarterly_archive": QUARTERLY_ARCHIVE},
        "method": "Parse only explicitly reported month-specific values from NSO report text. Cumulative/YTD figures are not stored as monthly observations. Missing values remain blank; no interpolation is performed.",
        "caveats": [
            "The release date is taken from the NSO archive listing; the page hash identifies the exact page retrieved during this build.",
            "Historical report pages may have been edited after their first publication. This archive therefore supports a release-date simulation, but is not a complete official historical-vintage database.",
            "GDP monthly spline values are not included and must not be used as observed targets.",
            "The GDP target and its backtest remain separate from this indicator-source file.",
        ],
    }
    data_path(MANIFEST_NAME, for_write=True).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Created {CSV_NAME}: {len(rows)} calendar months, {rows[0]['period']}–{rows[-1]['period']}")
    print("Coverage:", json.dumps(coverage, ensure_ascii=False))
    print(f"Archive fetch failures: {len(failures)}; publication dates present: {manifest['release_dates_available']}")


if __name__ == "__main__":
    main()
