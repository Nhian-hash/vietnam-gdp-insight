"""Backfill the current state of NSO release pages without changing data.

Usage: python scripts/archive_nso_vintages.py --backfill-current-state

This is an explicitly labelled present-day capture. It is not represented as
the original version published on each historical release date.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from build_nowcast_inputs import archive_releases, fetch
from data_paths import data_path
from source_vintages import INDEX_PATH, INFO_PATH, capture_source_vintage


def prior_hash_observations() -> dict[tuple[str, str], str]:
    """Use old lineage timestamps only when the current page hash matches."""
    observations: dict[tuple[str, str], str] = {}
    sources = (
        (data_path("nowcast_monthly_inputs.csv"), "period", "source_sha256", "retrieved_at_utc", "source_type"),
        (data_path("auto_refresh_lineage.csv"), "period", "source_sha256", "retrieved_at_utc", ""),
    )
    for path, period_col, hash_col, time_col, type_col in sources:
        if not path.is_file():
            continue
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                period = (row.get(period_col) or "").strip()
                if type_col and row.get(type_col) == "quarterly":
                    try:
                        year, month = map(int, period.split("-"))
                        period = f"{year:04d}-Q{(month - 1) // 3 + 1}"
                    except (ValueError, TypeError):
                        continue
                digest = (row.get(hash_col) or "").strip()
                timestamp = (row.get(time_col) or "").strip()
                if period and len(digest) == 64 and timestamp:
                    key = (period, digest)
                    observations[key] = min(observations.get(key, timestamp), timestamp)
    return observations


def archive_release(release: dict[str, str | int], observations: dict[tuple[str, str], str]) -> str:
    source_type = str(release["source_type"])
    year, month = int(release["year"]), int(release["month"])
    if source_type == "quarterly":
        dataset = "nso_quarterly_gdp_release"
        period = f"{year:04d}-Q{(month - 1) // 3 + 1}"
    else:
        dataset = "nso_monthly_economic_release"
        period = str(release["period"])
    raw = fetch(str(release["source_url"]))
    digest = hashlib.sha256(raw).hexdigest()
    prior_observation = observations.get((period, digest))
    record = capture_source_vintage(
        dataset=dataset,
        period=period,
        source_url=str(release["source_url"]),
        raw=raw,
        published_on=str(release.get("published_on", "")),
        first_observed_at_utc=prior_observation,
        capture_type="backfill_hash_matched_prior_observation" if prior_observation else "current_state_backfill",
    )
    return f"{dataset} {period}: {record['source_sha256']}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--backfill-current-state",
        action="store_true",
        help="Capture the current contents of historical NSO pages; this does not recover original publication versions.",
    )
    args = parser.parse_args()
    if not args.backfill_current_state:
        parser.error("explicitly pass --backfill-current-state to label historical captures accurately")

    releases = archive_releases("https://www.nso.gov.vn/bao-cao-tinh-hinh-kinh-te-xa-hoi-hang-thang/", "monthly")
    releases += archive_releases("https://www.nso.gov.vn/tai-khoan-quoc-gia/thong-cao-bao-chi/", "quarterly")
    unique = {
        (str(item["source_type"]), str(item["period"]), str(item["source_url"])): item
        for item in releases
    }
    selected = list(unique.values())
    print(f"Archiving {len(selected)} historical release-page current states; this is not original-vintage recovery.")
    observations = prior_hash_observations()

    failures: list[tuple[str, str]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(archive_release, release, observations): release for release in selected}
        for future in concurrent.futures.as_completed(futures):
            release = futures[future]
            try:
                future.result()
            except Exception as exc:
                failures.append((str(release.get("period", "")), str(exc)))
    if failures:
        for period, error in failures:
            print(f"FAILED {period}: {error}")
        raise RuntimeError(f"Could not archive {len(failures)} of {len(selected)} NSO release pages")
    with INDEX_PATH.open("r", encoding="utf-8-sig", newline="") as stream:
        index_rows = list(csv.DictReader(stream))
    hash_matches = sum(row.get("capture_type") == "backfill_hash_matched_prior_observation" for row in index_rows)
    completed = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    archive_info = json.loads(INFO_PATH.read_text(encoding="utf-8"))
    archive_info.update({
        "historical_backfill_completed_at_utc": completed,
        "historical_backfill_source_versions": len(index_rows),
        "historical_backfill_hash_matched_prior_observations": hash_matches,
    })
    temporary_info = INFO_PATH.with_suffix(".json.tmp")
    temporary_info.write_text(json.dumps(archive_info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary_info.replace(INFO_PATH)

    nowcast_manifest = data_path("nowcast_monthly_inputs_manifest.json")
    if nowcast_manifest.is_file():
        manifest = json.loads(nowcast_manifest.read_text(encoding="utf-8"))
        manifest["source_vintage_archive"] = {
            "index_path": "data/source_vintages/nso/index.csv",
            "archive_started_at_utc": archive_info.get("archive_started_at_utc"),
            "historical_backfill_completed_at_utc": completed,
            "indexed_source_versions": len(index_rows),
            "hash_matches_to_prior_retrievals": hash_matches,
            "backfill_capture_type": "current_state_backfill",
            "as_of_lookup": "scripts/source_vintages.py:source_payload_as_of(dataset, period, as_of_utc)",
        }
        caveats = manifest.setdefault("caveats", [])
        caveats[:] = [item for item in caveats if "Historical report pages may have been edited" not in item]
        caveats.append(
            f"Historical NSO pages were backfilled at {completed}; {hash_matches} content hashes matched an earlier recorded retrieval. Other backfilled pages represent current retrieved state, not first publication."
        )
        temporary_manifest = nowcast_manifest.with_suffix(".json.tmp")
        temporary_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary_manifest.replace(nowcast_manifest)
    print(f"Archived {len(selected)} current-state NSO release page(s); {hash_matches} matched an earlier recorded raw hash.")


if __name__ == "__main__":
    main()
