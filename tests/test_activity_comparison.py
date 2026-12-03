"""Source-data and API checks for cross-sector economic activity comparison."""
from __future__ import annotations

import csv
import re
import unittest
from pathlib import Path

from api.activity_comparison import prepare_activity_comparison
from api.insight_config import FORBIDDEN_CAUSAL_PHRASES
from api.insights import generate_insights
from api.main import compare_economic_activities


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "nso" / "processed"


def read_rows(file_name: str) -> list[dict[str, str]]:
    with (DATA / file_name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


ANNUAL = read_rows("du_lieu_gdp_nganh_chi_tiet.csv")
REAL_SECTORS = read_rows("du_lieu_gdp_thuc_theo_nganh.csv")
PARTIAL = read_rows("du_lieu_gdp_nganh_chi_tiet_2026.csv")


class ActivityComparisonTests(unittest.TestCase):
    def prepare(self, **kwargs):
        return prepare_activity_comparison(ANNUAL, REAL_SECTORS, PARTIAL, **kwargs)

    def test_latest_defaults_to_latest_complete_annual_year_and_matches_source(self) -> None:
        result = self.prepare()
        self.assertEqual(result["period"], "2025")
        self.assertEqual(result["latest_complete_year"], 2025)
        self.assertEqual(len(result["rows"]), 10)
        by_name = {row["activity"]: row for row in self.prepare(period="2025", limit=0)["rows"]}
        expected = {
            "Công nghiệp chế biến, chế tạo": (2.351995, "growth_contribution"),
            "Xây dựng": (0.632434, "growth_contribution"),
            "Bán buôn, bán lẻ; sửa chữa ô tô, mô tô, xe máy": (0.792997, "growth_contribution"),
            "Vận tải, kho bãi": (0.648796, "growth_contribution"),
        }
        for name, (value, field) in expected.items():
            self.assertAlmostEqual(by_name[name][field], value, places=5)
        self.assertEqual(by_name["Công nghiệp chế biến, chế tạo"]["status"], "uoc_tinh")

    def test_broad_sectors_do_not_mix_tax_with_producing_sectors(self) -> None:
        result = self.prepare(period="2025", level="sector", limit=0)
        sectors = [row for row in result["rows"] if row["category_type"] == "sector"]
        taxes = [row for row in result["rows"] if row["category_type"] == "gdp_item"]
        self.assertEqual({row["sector_key"] for row in sectors}, {"agriculture", "industry", "services"})
        self.assertEqual(len(taxes), 1)
        self.assertEqual(taxes[0]["sector_key"], "taxes")
        self.assertAlmostEqual(sum(row["gdp_share_pct"] for row in sectors), 92.03, places=2)

    def test_2026_q3_keeps_contribution_share_unit_and_does_not_invent_levels(self) -> None:
        result = self.prepare(period="2026-Q3", level="activity", limit=0)
        self.assertEqual(result["mode"], "partial")
        self.assertEqual(result["level"], "sector")
        self.assertEqual(len(result["rows"]), 3)
        self.assertEqual(result["contribution_unit"], "share_of_total_gva_growth_pct")
        self.assertTrue(all(row["nominal_gdp"] is None for row in result["rows"]))
        self.assertTrue(all(row["gdp_share_pct"] is None for row in result["rows"]))
        self.assertAlmostEqual(sum(row["growth_contribution"] for row in result["rows"]), 100.0, places=2)

    def test_2026_nine_month_detail_excludes_industry_parent_and_keeps_missing_shares_missing(self) -> None:
        result = self.prepare(period="2026-9M", level="activity", limit=0)
        self.assertEqual(len(result["rows"]), 9)
        self.assertFalse(any(row["activity"].casefold() == "công nghiệp" for row in result["rows"]))
        self.assertTrue(all(row["gdp_share_pct"] is None for row in result["rows"]))
        self.assertTrue(all(row["nominal_gdp"] is None for row in result["rows"]))
        broad = self.prepare(period="2026-9M", level="sector", limit=0)
        self.assertAlmostEqual(sum(row["gdp_share_pct"] for row in broad["rows"]), 91.97, places=2)

    def test_filters_sorting_and_limit_share_one_consistent_row_set(self) -> None:
        result = self.prepare(period="2025", area="services", limit=5, sort_by="contribution")
        self.assertEqual(len(result["rows"]), 5)
        self.assertTrue(all(row["sector_key"] == "services" for row in result["rows"]))
        values = [row["growth_contribution"] for row in result["rows"]]
        self.assertEqual(values, sorted(values, reverse=True))
        searched = self.prepare(period="2025", search="vận tải", limit=0)
        self.assertEqual([row["activity"] for row in searched["rows"]], ["Vận tải, kho bãi"])

    def test_generated_insights_are_deterministic_non_causal_and_keep_units(self) -> None:
        data = self.prepare(period="2025", level="activity", limit=0)
        statements = generate_insights("activity-comparison", data)
        self.assertTrue(statements)
        self.assertEqual(statements, generate_insights("activity-comparison", data))
        self.assertTrue(any("điểm phần trăm" in statement for statement in statements))
        self.assertTrue(any("ước tính" in statement for statement in statements))
        for statement in statements:
            for phrase in FORBIDDEN_CAUSAL_PHRASES:
                self.assertIsNone(
                    re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", statement, flags=re.IGNORECASE),
                    msg=f"Cụm nhân quả '{phrase}' xuất hiện trong: {statement}",
                )

    def test_fastapi_handler_returns_metadata_and_insights_from_current_data(self) -> None:
        result = compare_economic_activities(
            period="2025", area="all", level="activity", limit=5,
            sort_by="nominal", direction="desc", search=None,
        )
        self.assertEqual(result["period"], "2025")
        self.assertTrue(result["data_version"])
        self.assertEqual(result["insight_status"], "ready")
        self.assertEqual(len(result["rows"]), 5)


if __name__ == "__main__":
    unittest.main()
