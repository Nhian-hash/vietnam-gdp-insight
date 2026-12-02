"""Checks for V-MEST's precomputed HP and ADF diagnostic displays."""
from __future__ import annotations

import re
import unittest

from api.insight_config import FORBIDDEN_CAUSAL_PHRASES, HP_NEAR_TREND_THRESHOLD_PCT
from api.insights import generate_insights
from api.main import automated_insights, get_dataset


class HpCycleInsightTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rows = [
            {
                "nam": year,
                "gdp_thuc_quan_sat_usd_2015": float(year) * 1_000_000_000,
                "gdp_xu_huong_hp_usd_2015": float(year) * 990_000_000,
                "chu_ky_hp_pct_so_voi_xu_huong": cycle,
            }
            for year, cycle in zip(range(2010, 2018), (-2.0, -1.5, -1.0, -0.4, 0.1, 0.6, 1.5, 0.25))
        ]

    def test_hp_insight_is_deterministic_and_non_causal(self) -> None:
        data = {"hp_rows": self.rows, "source": "Nguồn mẫu; HP λ=6,25"}
        statements = generate_insights("hp-cycle", data)

        self.assertEqual(len(statements), 4)
        self.assertIn("2010 đến năm 2017", statements[0])
        self.assertIn("nằm trong ngưỡng gần xu hướng HP", statements[1])
        self.assertIn("±0,50%", statements[1])
        self.assertIn("-2,00% năm 2010", statements[2])
        self.assertIn("+1,50% năm 2016", statements[2])
        self.assertIn("giai đoạn 2010–2013", statements[3])
        self.assertEqual(statements, generate_insights("hp-cycle", data))
        for statement in statements:
            for phrase in FORBIDDEN_CAUSAL_PHRASES:
                self.assertIsNone(
                    re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", statement, re.IGNORECASE),
                    msg=f"Cụm nhân quả '{phrase}' xuất hiện trong: {statement}",
                )

    def test_hp_insight_obeys_selected_range_and_near_threshold(self) -> None:
        statements = generate_insights(
            "hp-cycle",
            {"hp_rows": self.rows, "from_year": 2016, "to_year": 2017},
        )

        self.assertEqual(len(statements), 3)
        self.assertIn("2016 đến năm 2017", statements[0])
        self.assertIn("±" + f"{HP_NEAR_TREND_THRESHOLD_PCT:.2f}".replace(".", ",") + "%", statements[1])
        self.assertEqual(generate_insights("hp-cycle", {"hp_rows": []}), [])


class TimeSeriesDatasetIntegrationTests(unittest.TestCase):
    def test_dataset_api_exposes_precomputed_hp_and_adf_rows(self) -> None:
        hp_file = "du_lieu_phan_ra_gdp_thuc_hang_nam.csv"
        adf_file = "ket_qua_kiem_dinh_adf.csv"
        hp_response = get_dataset(hp_file, offset=0, limit=10000, from_year=None, to_year=None)
        adf_response = get_dataset(adf_file, offset=0, limit=10000, from_year=None, to_year=None)

        self.assertEqual(hp_response["total_rows"], 41)
        self.assertIn("gdp_xu_huong_hp_usd_2015", hp_response["dataset"]["columns"])
        self.assertEqual(hp_response["rows"][-1]["nam"], 2025)
        self.assertAlmostEqual(hp_response["rows"][-1]["gdp_thuc_quan_sat_usd_2015"], 437_707_289_646.96, places=2)
        self.assertAlmostEqual(hp_response["rows"][-1]["gdp_xu_huong_hp_usd_2015"], 432_795_099_217.85, places=2)
        self.assertAlmostEqual(hp_response["rows"][-1]["chu_ky_hp_pct_so_voi_xu_huong"], 1.13499216, places=8)
        self.assertEqual(adf_response["total_rows"], 2)
        self.assertEqual(adf_response["dataset"]["columns"][-1], "ghi_chu")

    def test_adf_api_insight_uses_current_range_from_saved_hp_csv(self) -> None:
        response = automated_insights("hp-cycle", from_year=2025, to_year=2025)
        self.assertEqual(response["section_id"], "hp-cycle")
        self.assertEqual(response["insight_status"], "ready")
        self.assertEqual(response["source_files"], ["du_lieu_phan_ra_gdp_thuc_hang_nam.csv"])
        self.assertTrue(any("1,13%" in sentence and "2025" in sentence for sentence in response["statements"]))


if __name__ == "__main__":
    unittest.main()
