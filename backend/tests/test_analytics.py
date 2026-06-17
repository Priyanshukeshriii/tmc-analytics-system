"""
test_analytics.py — Unit tests for the analytics aggregation engine.
"""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from analytics.analytics_service import AnalyticsService


class TestAnalyticsService(unittest.TestCase):
    """
    Tests the analytics service mapping by mocking the underlying engine.
    """

    def setUp(self):
        self.mock_db = MagicMock()
        self.service = AnalyticsService(self.mock_db)

        # Mock the engine responses
        self.service.engine.get_time_series_counts = MagicMock(return_value=[{"period": "2024-01-01T00:00:00", "count": 50}])
        self.service.engine.get_peak_hour = MagicMock(return_value={"hour": 17, "count": 120})
        self.service.engine.get_distribution = MagicMock(side_effect=self._mock_distribution)

    def _mock_distribution(self, dimension, camera_id):
        if dimension == "vehicle_group":
            return {"Car Class": 40, "Truck Class": 10}
        return {"left": 25, "straight": 25}

    def test_get_hourly_analytics(self):
        result = self.service.get_hourly_analytics("cam_01")
        
        self.assertEqual(result["interval"], "hour")
        self.assertEqual(result["summary"]["peak_hour"]["hour"], 17)
        self.assertEqual(result["summary"]["vehicle_classes"]["Car Class"], 40)
        self.service.engine.get_time_series_counts.assert_called_with("hour", "cam_01")

    def test_get_daily_analytics(self):
        result = self.service.get_daily_analytics()
        
        self.assertEqual(result["interval"], "day")
        self.assertEqual(result["timeseries"][0]["count"], 50)
        self.service.engine.get_time_series_counts.assert_called_with("day", None)

    def test_get_monthly_analytics(self):
        result = self.service.get_monthly_analytics("cam_02")
        
        self.assertEqual(result["interval"], "month")
        self.service.engine.get_time_series_counts.assert_called_with("month", "cam_02")
        self.service.engine.get_peak_hour.assert_called_with("cam_02")


if __name__ == "__main__":
    unittest.main(verbosity=2)
