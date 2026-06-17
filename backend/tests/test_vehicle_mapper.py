"""
test_vehicle_mapper.py — Unit tests for the vehicle category grouping logic.
"""

import unittest

from classification.vehicle_mapper import VehicleMapper, GroupingResult


class TestVehicleMapper(unittest.TestCase):

    def test_motorcycle_mapping(self):
        self.assertEqual(VehicleMapper.get_group("motorcycle"), "Two Wheeler")

    def test_car_class_mapping(self):
        self.assertEqual(VehicleMapper.get_group("car"), "Car Class")
        self.assertEqual(VehicleMapper.get_group("auto_rickshaw"), "Car Class")

    def test_truck_class_mapping(self):
        self.assertEqual(VehicleMapper.get_group("truck"), "Truck Class")
        self.assertEqual(VehicleMapper.get_group("bus"), "Truck Class")
        self.assertEqual(VehicleMapper.get_group("pickup"), "Truck Class")

    def test_case_insensitivity_and_whitespace(self):
        self.assertEqual(VehicleMapper.get_group("  CAR  "), "Car Class")
        self.assertEqual(VehicleMapper.get_group("Bus"), "Truck Class")
        self.assertEqual(VehicleMapper.get_group("MoToRcYcLe"), "Two Wheeler")

    def test_unknown_label_fallback(self):
        self.assertEqual(VehicleMapper.get_group("bicycle"), "Unknown")
        self.assertEqual(VehicleMapper.get_group("pedestrian"), "Unknown")
        self.assertEqual(VehicleMapper.get_group(""), "Unknown")

    def test_map_vehicle_to_dict(self):
        result = VehicleMapper.map_vehicle(track_id=10, label="truck")
        
        self.assertIsInstance(result, GroupingResult)
        self.assertEqual(result.track_id, 10)
        self.assertEqual(result.vehicle_group, "Truck Class")
        
        expected_dict = {
            "track_id": 10,
            "vehicle_group": "Truck Class"
        }
        self.assertEqual(result.to_dict(), expected_dict)


if __name__ == "__main__":
    unittest.main(verbosity=2)
