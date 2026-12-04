from __future__ import annotations

import unittest

from scripts.validate_auto_refresh import validate_version_id


class SnapshotVersioningTests(unittest.TestCase):
    def test_accepts_dated_version_with_matching_fingerprint(self) -> None:
        fingerprint = "e1104a" + "0" * 58
        validate_version_id("gdp-04122026-e1104a", fingerprint)

    def test_accepts_legacy_version_with_matching_fingerprint(self) -> None:
        fingerprint = "08a9bbeb2d5d" + "0" * 52
        validate_version_id("gdp-08a9bbeb2d5d", fingerprint)

    def test_rejects_invalid_date_or_mismatched_fingerprint(self) -> None:
        fingerprint = "e1104a" + "0" * 58
        for version_id in ("gdp-32132026-e1104a", "gdp-04122026-abcdef"):
            with self.subTest(version_id=version_id), self.assertRaises(RuntimeError):
                validate_version_id(version_id, fingerprint)


if __name__ == "__main__":
    unittest.main()
