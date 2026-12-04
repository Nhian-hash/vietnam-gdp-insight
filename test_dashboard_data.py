from __future__ import annotations

import json
import unittest

from api.main import dashboard_data


class DashboardDataTests(unittest.TestCase):
    def test_dashboard_snapshot_ignores_following_javascript_assignments(self) -> None:
        response = dashboard_data()
        payload = json.loads(response.body)

        self.assertEqual(response.status_code, 200)
        self.assertIsInstance(payload["data"].get("latest"), dict)
        self.assertEqual(payload["data_version"], payload["data"]["version"]["id"])


if __name__ == "__main__":
    unittest.main()
