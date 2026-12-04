"""Incrementally refresh recent NSO monthly inputs for the nowcast branch.

This updater is intentionally isolated from the existing analysis data files.
It checks the recent archive window, replaces only rows whose source page
changed, and exits successfully with the previous snapshot intact if NSO is
temporarily unreachable.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

from data_paths import data_path
from build_nowcast_inputs import (
    CSV_NAME,
    MANIFEST_NAME,
    MONTHLY_ARCHIVE,
    QUARTERLY_ARCHIVE,
    archive_page,
    extract_monthly_features,
    parse_release_period,
    select_release_candidates,
)

CSV_FIELDS = [
    "period", "year", "month", "published_on", "source_type", "source_url", "source_title",
    "source_status", "iip_yoy_pct", "cpi_yoy_pct", "retail_yoy_pct", "retail_current_vnd",
    "exports_usd", "imports_usd", "source_sha256", "retrieved_at_utc",
]
CHECKBACK_MONTHS = 6
PAGES_PER_ARCHIVE = 3


def period_index(value: str) -> int:
    year, month = map(int, value.split("-"))
    return year * 12 + month


def lower_bound_period(current: date) -> str:
    index = current.year * 12 + current.month - CHECKBACK_MONTHS
    year, month = divmod(index - 1, 12)
    return f"{year:04d}-{month + 1:02d}"


def recent_releases(base_url: str, source_type: str, lower_bound: str) -> list[dict[str, str | int]]:
    releases: list[dict[str, str | int]] = []
    for page_number in range(1, PAGES_PER_ARCHIVE + 1):
        try:
            _, parser = archive_page(base_url, page_number)
        except Exception as exc:
            if page_number == 1:
                raise
            print(f"Archive page {page_number} skipped: {exc}")
            break
        for href, title in parser.links:
            url = href.strip()
            if not url.startswith("https://www.nso.gov.vn/"):
                continue
            if source_type == "monthly" and "bao cao tinh hinh kinh te" not in _norm(title):
                continue
            if source_type == "quarterly" and (
                "thong cao bao chi" not in _norm(title) or "kinh te" not in _norm(title)
            ):
                continue
            parsed = parse_release_period(title)
            if not parsed:
                continue
            year, month, published_on = parsed
            period = f"{year:04d}-{month:02d}"
            if period_index(period) < period_index(lower_bound):
                continue
            releases.append({
                "year": year, "month": month, "period": period, "published_on": published_on,
                "source_url": url, "source_type": source_type, "source_title": " ".join(title.split()),
                "capture_type": "scheduled_retrieval",
            })
    return releases


def _norm(value: str) -> str:
    import unicodedata

    text = unicodedata.normalize("NFKD", value.lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).replace("đ", "d")
    return re.sub(r"\s+", " ", text).strip()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def coverage(rows: list[dict[str, str]]) -> dict[str, int]:
    columns = ("iip_yoy_pct", "cpi_yoy_pct", "retail_yoy_pct", "retail_current_vnd", "exports_usd", "imports_usd")
    return {column: sum(bool(row.get(column, "").strip()) for row in rows) for column in columns}


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def write_json(path: Path, payload: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main() -> None:
    csv_path = data_path(CSV_NAME)
    manifest_path = data_path(MANIFEST_NAME)
    try:
        rows = read_csv(csv_path)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        current = date.today()
        floor = lower_bound_period(current)
        releases = recent_releases(MONTHLY_ARCHIVE, "monthly", floor)
        releases += recent_releases(QUARTERLY_ARCHIVE, "quarterly", floor)
    except Exception as exc:
        print(f"Nowcast inputs were not refreshed; keeping the last good snapshot: {exc}")
        return

    selected = select_release_candidates(releases)
    if not selected:
        print("No recent NSO release found; keeping the last good nowcast input snapshot.")
        return

    by_period = {row["period"]: row for row in rows}
    retrieved_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    changed_periods: list[str] = []
    failures: list[dict[str, str]] = []
    for release in selected:
        period = str(release["period"])
        try:
            values, digest = extract_monthly_features(release)
        except Exception as exc:
            failures.append({"period": period, "url": str(release["source_url"]), "error": str(exc)})
            continue
        prior = by_period.get(period, {})
        candidate = {
            "period": period, "year": str(release["year"]), "month": str(release["month"]),
            "published_on": str(release["published_on"]), "source_type": str(release["source_type"]),
            "source_url": str(release["source_url"]), "source_title": str(release["source_title"]),
            "source_status": "published_release", **{
                key: "" if value is None else str(value) for key, value in values.items()
            },
            "source_sha256": digest, "retrieved_at_utc": retrieved_at,
        }
        comparable = [key for key in CSV_FIELDS if key != "retrieved_at_utc"]
        if prior and all(str(prior.get(key, "")) == str(candidate.get(key, "")) for key in comparable):
            continue
        by_period[period] = candidate
        changed_periods.append(period)

    if not changed_periods:
        if failures:
            print(f"Recent source pages could not be parsed ({len(failures)}); unchanged rows were preserved.")
        else:
            print(f"Checked {len(selected)} recent NSO release(s); nowcast inputs are unchanged.")
        return

    ordered = [by_period[key] for key in sorted(by_period)]
    write_csv(csv_path, ordered)
    released = [row for row in ordered if row.get("source_status") == "published_release"]
    manifest.update({
        "dataset": CSV_NAME,
        "observations": len(ordered),
        "period_start": ordered[0]["period"],
        "period_end": ordered[-1]["period"],
        "months_with_source_release": len(released),
        "months_missing_archive_release": [row["period"] for row in ordered if row.get("source_status") != "published_release"],
        "coverage_by_variable": coverage(ordered),
        "release_dates_available": sum(bool(row.get("published_on")) for row in released),
        "last_incremental_refresh_utc": retrieved_at,
        "last_changed_periods": changed_periods,
        "last_refresh_parse_failures": failures,
    })
    write_json(manifest_path, manifest)
    print(f"Updated nowcast inputs for {', '.join(changed_periods)}; {len(failures)} source parse failure(s).")


if __name__ == "__main__":
    main()
