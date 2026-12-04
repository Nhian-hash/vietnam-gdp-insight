"""Immutable storage and as-of lookup for source documents used by V-MEST.

The archive preserves exact response bytes from the time V-MEST retrieved a
page. It cannot recreate a pre-archive version that was never saved.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_ROOT = ROOT / "data" / "source_vintages" / "nso"
INDEX_PATH = ARCHIVE_ROOT / "index.csv"
INFO_PATH = ARCHIVE_ROOT / "archive_manifest.json"
INDEX_FIELDS = [
    "dataset", "period", "source_url", "published_on", "captured_at_utc", "first_observed_at_utc",
    "source_sha256", "bytes", "relative_path", "capture_type",
]
_INDEX_LOCK = threading.RLock()


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _safe_part(value: str) -> str:
    part = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())
    if not part or part in {".", ".."}:
        raise ValueError(f"Unsafe vintage path component: {value!r}")
    return part


def _read_index() -> list[dict[str, str]]:
    if not INDEX_PATH.exists():
        return []
    with INDEX_PATH.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def capture_source_vintage(
    *,
    dataset: str,
    period: str,
    source_url: str,
    raw: bytes,
    published_on: str = "",
    captured_at_utc: str | None = None,
    first_observed_at_utc: str | None = None,
    capture_type: str = "scheduled_retrieval",
) -> dict[str, str]:
    """Write a source response once and index its first observed retrieval."""
    if not raw:
        raise ValueError("Refusing to archive an empty source response")
    if not source_url.startswith("https://"):
        raise ValueError("Source vintage URL must use HTTPS")

    digest = hashlib.sha256(raw).hexdigest()
    dataset_part, period_part = _safe_part(dataset), _safe_part(period)
    relative = Path("data/source_vintages/nso") / dataset_part / period_part / f"{digest}.html"
    payload_path = ROOT / relative
    captured = captured_at_utc or utc_now()
    first_observed = first_observed_at_utc or captured
    record = {
        "dataset": dataset,
        "period": period,
        "source_url": source_url,
        "published_on": published_on,
        "captured_at_utc": captured,
        "first_observed_at_utc": first_observed,
        "source_sha256": digest,
        "bytes": str(len(raw)),
        "relative_path": relative.as_posix(),
        "capture_type": capture_type,
    }

    with _INDEX_LOCK:
        payload_path.parent.mkdir(parents=True, exist_ok=True)
        if payload_path.exists():
            existing_digest = hashlib.sha256(payload_path.read_bytes()).hexdigest()
            if existing_digest != digest:
                raise RuntimeError(f"Content-addressed vintage is corrupted: {relative}")
        else:
            temporary = payload_path.with_suffix(payload_path.suffix + ".tmp")
            temporary.write_bytes(raw)
            temporary.replace(payload_path)

        rows = _read_index()
        key = (dataset, period, digest)
        existing = next((row for row in rows if (row.get("dataset"), row.get("period"), row.get("source_sha256")) == key), None)
        period_rows = [row for row in rows if (row.get("dataset"), row.get("period")) == (dataset, period)]
        latest_period_row = max(
            period_rows,
            key=lambda row: row.get("first_observed_at_utc", "") or row.get("captured_at_utc", ""),
            default=None,
        )
        index_changed = False
        if existing is None:
            rows.append(record)
            index_changed = True
        elif latest_period_row and latest_period_row.get("source_sha256") != digest:
            # Record a new observation event when a previously seen payload
            # reappears after another version. This preserves A -> B -> A
            # histories without writing duplicate rows on every poll.
            rows.append(record)
            index_changed = True
        else:
            prior_time = existing.get("first_observed_at_utc", "") or existing.get("captured_at_utc", "")
            if first_observed < prior_time:
                existing["first_observed_at_utc"] = first_observed
                index_changed = True
        if index_changed:
            rows.sort(key=lambda row: (row.get("dataset", ""), row.get("period", ""), row.get("first_observed_at_utc", ""), row.get("source_sha256", "")))
            INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
            temporary_index = INDEX_PATH.with_suffix(".csv.tmp")
            with temporary_index.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=INDEX_FIELDS, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(rows)
            temporary_index.replace(INDEX_PATH)

        if not INFO_PATH.exists():
            archive_info = {
                "schema_version": 1,
                "archive_started_at_utc": captured,
                "scope": "Exact NSO monthly and quarterly release-page response bytes captured by V-MEST.",
                "capture_policy": "Content-addressed, write-once storage; a new source hash creates a new vintage entry.",
                "historical_limit": "Backfilled documents represent their current retrieved state, not the original publication state. No vintage before archive start is inferred.",
                "legacy_hash_evidence": "A prior retrieved_at_utc is used as first_observed_at_utc only when the current raw response exactly matches a previously recorded source SHA-256.",
            }
            temporary_info = INFO_PATH.with_suffix(".json.tmp")
            temporary_info.write_text(json.dumps(archive_info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            temporary_info.replace(INFO_PATH)

    return record


def vintages_as_of(dataset: str, period: str, as_of_utc: str) -> list[dict[str, str]]:
    """Return the latest observed source version available by an as-of time.

    The returned list has zero or one entry. The timestamp is the actual V-MEST
    retrieval time, not the source's displayed publication date.
    """
    cutoff_text = as_of_utc.strip().replace("+00:00", "Z")
    cutoff = datetime.fromisoformat(cutoff_text[:-1] + "+00:00" if cutoff_text.endswith("Z") else cutoff_text)
    if cutoff.tzinfo is None:
        raise ValueError("as_of_utc must include a timezone")
    candidates = []
    for row in _read_index():
        if row.get("dataset") != dataset or row.get("period") != period:
            continue
        captured_text = row.get("first_observed_at_utc", "") or row.get("captured_at_utc", "")
        try:
            captured = datetime.fromisoformat(captured_text.replace("Z", "+00:00"))
        except ValueError:
            continue
        if captured <= cutoff:
            candidates.append((captured, row))
    if not candidates:
        return []
    _, selected = max(candidates, key=lambda item: item[0])
    return [selected]


def list_source_vintages(
    *,
    dataset: str | None = None,
    period: str | None = None,
    as_of_utc: str | None = None,
) -> list[dict[str, str]]:
    """List archived observations, optionally resolving one vintage per period."""
    rows = [
        row for row in _read_index()
        if (dataset is None or row.get("dataset") == dataset)
        and (period is None or row.get("period") == period)
    ]
    if as_of_utc is None:
        return rows

    cutoff_text = as_of_utc.strip().replace("+00:00", "Z")
    cutoff = datetime.fromisoformat(cutoff_text[:-1] + "+00:00" if cutoff_text.endswith("Z") else cutoff_text)
    if cutoff.tzinfo is None:
        raise ValueError("as_of_utc must include a timezone")
    selected: dict[tuple[str, str], tuple[datetime, dict[str, str]]] = {}
    for row in rows:
        captured_text = row.get("first_observed_at_utc", "") or row.get("captured_at_utc", "")
        try:
            captured = datetime.fromisoformat(captured_text.replace("Z", "+00:00"))
        except ValueError:
            continue
        if captured <= cutoff:
            key = (row.get("dataset", ""), row.get("period", ""))
            if key not in selected or captured > selected[key][0]:
                selected[key] = (captured, row)
    return [item[1] for item in sorted(selected.values(), key=lambda item: (item[1].get("dataset", ""), item[1].get("period", "")))]


def source_payload_as_of(dataset: str, period: str, as_of_utc: str) -> tuple[dict[str, str], bytes] | None:
    """Read the exact archived bytes available as of a timestamp, if captured."""
    versions = vintages_as_of(dataset, period, as_of_utc)
    if not versions:
        return None
    record = versions[0]
    path = (ROOT / record["relative_path"]).resolve()
    if not path.is_relative_to(ARCHIVE_ROOT.resolve()) or not path.is_file():
        raise RuntimeError("The selected vintage payload is missing or outside the archive")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != record["source_sha256"]:
        raise RuntimeError("The selected vintage payload failed its SHA-256 check")
    return record, raw


def validate_archive() -> list[str]:
    """Return validation errors for the raw archive and index."""
    errors: list[str] = []
    seen: set[tuple[str, str, str, str]] = set()
    for row in _read_index():
        dataset, period, digest = row.get("dataset", ""), row.get("period", ""), row.get("source_sha256", "")
        key = (dataset, period, digest, row.get("captured_at_utc", ""))
        if key in seen:
            errors.append(f"duplicate vintage capture event: {dataset} {period} {digest}")
        seen.add(key)
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            errors.append(f"invalid SHA-256 in vintage index: {dataset} {period}")
            continue
        relative = row.get("relative_path", "")
        payload_path = (ROOT / relative).resolve()
        if not payload_path.is_relative_to(ARCHIVE_ROOT.resolve()):
            errors.append(f"vintage path escapes archive root: {relative}")
            continue
        if not payload_path.is_file():
            errors.append(f"missing vintage payload: {relative}")
            continue
        raw = payload_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            errors.append(f"vintage hash mismatch: {relative}")
        if len(raw) != int(row.get("bytes", "-1")):
            errors.append(f"vintage byte-count mismatch: {relative}")
        for field in ("dataset", "period", "source_url", "captured_at_utc", "first_observed_at_utc", "capture_type"):
            if not row.get(field):
                errors.append(f"missing {field} in vintage record: {relative}")
        for field in ("captured_at_utc", "first_observed_at_utc"):
            try:
                datetime.fromisoformat(row[field].replace("Z", "+00:00"))
            except (KeyError, ValueError):
                errors.append(f"invalid {field} in vintage record: {relative}")
    return errors
