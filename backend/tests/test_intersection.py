"""
test_intersection.py — Unit tests for the intersection config system.

Tests are structured in four groups:
  1. validate_polygon()      — vertex count, type checking, numeric validation.
  2. point_in_polygon()      — ray-casting inside/outside/edge cases.
  3. ConfigLoader            — save, load, list, delete, atomic write.
  4. IntersectionManager     — load_all, save, delete, contains_point,
                               classify_exit_zone, multi-intersection support.

All tests use a ``tempfile.TemporaryDirectory`` so nothing touches real disk.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

import numpy as np

from config.config_loader import ConfigLoader
from config.intersection_manager import (
    IntersectionManager,
    IntersectionConfig,
    Polygon,
    PolygonValidationError,
    validate_polygon,
    point_in_polygon,
    ZONE_KEYS,
)


# --------------------------------------------------------------------------- #
# Helpers                                                                      #
# --------------------------------------------------------------------------- #

def _sample_config() -> dict:
    """Return a minimal valid intersection config dict."""
    return {
        "name": "Test Intersection",
        "entry_zone": [[100, 300], [300, 300], [300, 480], [100, 480]],
        "left_exit_zone": [[0, 0], [90, 0], [90, 290], [0, 290]],
        "right_exit_zone": [[400, 0], [640, 0], [640, 290], [400, 290]],
        "straight_exit_zone": [[100, 0], [300, 0], [300, 290], [100, 290]],
    }


def _write_json(directory: Path, filename: str, data: dict) -> Path:
    """Write a JSON file and return its path."""
    path = directory / filename
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    return path


# =========================================================================== #
# 1. validate_polygon                                                          #
# =========================================================================== #

class TestValidatePolygon(unittest.TestCase):

    def test_valid_triangle(self):
        poly = validate_polygon([[0, 0], [10, 0], [5, 10]])
        self.assertEqual(poly.num_vertices, 3)

    def test_valid_rectangle(self):
        poly = validate_polygon([[0, 0], [10, 0], [10, 10], [0, 10]])
        self.assertEqual(poly.num_vertices, 4)

    def test_rejects_too_few_vertices(self):
        with self.assertRaises(PolygonValidationError):
            validate_polygon([[0, 0], [10, 10]])

    def test_rejects_single_vertex(self):
        with self.assertRaises(PolygonValidationError):
            validate_polygon([[5, 5]])

    def test_rejects_empty_list(self):
        with self.assertRaises(PolygonValidationError):
            validate_polygon([])

    def test_rejects_non_list(self):
        with self.assertRaises(PolygonValidationError):
            validate_polygon("not a polygon")

    def test_rejects_non_numeric_vertex(self):
        with self.assertRaises(PolygonValidationError):
            validate_polygon([[0, 0], [10, "abc"], [5, 10]])

    def test_rejects_vertex_wrong_length(self):
        with self.assertRaises(PolygonValidationError):
            validate_polygon([[0, 0, 0], [10, 0], [5, 10]])

    def test_float_vertices(self):
        poly = validate_polygon([[0.5, 1.5], [10.1, 0.9], [5.5, 10.3]])
        self.assertEqual(poly.num_vertices, 3)
        self.assertAlmostEqual(poly.points[0][0], 0.5)

    def test_to_list_roundtrip(self):
        raw = [[1, 2], [3, 4], [5, 6]]
        poly = validate_polygon(raw)
        result = poly.to_list()
        for expected, actual in zip(raw, result):
            self.assertAlmostEqual(expected[0], actual[0])
            self.assertAlmostEqual(expected[1], actual[1])

    def test_zone_name_in_error_message(self):
        with self.assertRaises(PolygonValidationError) as cm:
            validate_polygon([], zone_name="entry_zone")
        self.assertIn("entry_zone", str(cm.exception))


# =========================================================================== #
# 2. point_in_polygon — ray-casting                                           #
# =========================================================================== #

class TestPointInPolygon(unittest.TestCase):

    def setUp(self):
        # Unit square: (0,0) → (10,0) → (10,10) → (0,10)
        self.square = validate_polygon([[0, 0], [10, 0], [10, 10], [0, 10]])

    def test_inside(self):
        self.assertTrue(point_in_polygon(self.square, (5, 5)))

    def test_outside_right(self):
        self.assertFalse(point_in_polygon(self.square, (15, 5)))

    def test_outside_above(self):
        self.assertFalse(point_in_polygon(self.square, (5, -5)))

    def test_outside_below(self):
        self.assertFalse(point_in_polygon(self.square, (5, 15)))

    def test_outside_left(self):
        self.assertFalse(point_in_polygon(self.square, (-5, 5)))

    def test_concave_polygon_inside(self):
        # L-shaped polygon
        l_shape = validate_polygon([
            [0, 0], [10, 0], [10, 5], [5, 5], [5, 10], [0, 10]
        ])
        self.assertTrue(point_in_polygon(l_shape, (2, 2)))    # bottom part
        self.assertTrue(point_in_polygon(l_shape, (2, 8)))    # top-left part

    def test_concave_polygon_outside(self):
        l_shape = validate_polygon([
            [0, 0], [10, 0], [10, 5], [5, 5], [5, 10], [0, 10]
        ])
        # Top-right notch should be outside
        self.assertFalse(point_in_polygon(l_shape, (8, 8)))

    def test_far_away_point(self):
        self.assertFalse(point_in_polygon(self.square, (1000, 1000)))


# =========================================================================== #
# 3. ConfigLoader — file I/O                                                  #
# =========================================================================== #

class TestConfigLoader(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmpdir.name)
        self.loader = ConfigLoader(self.tmp_path)

    def tearDown(self):
        self._tmpdir.cleanup()

    def test_list_ids_empty(self):
        self.assertEqual(self.loader.list_ids(), [])

    def test_save_and_load(self):
        data = _sample_config()
        self.loader.save("test_int", data)

        loaded = self.loader.load("test_int")
        self.assertEqual(loaded["name"], "Test Intersection")
        self.assertEqual(len(loaded["entry_zone"]), 4)

    def test_list_ids_after_save(self):
        self.loader.save("alpha", {"entry_zone": [[0,0],[1,0],[1,1]]})
        self.loader.save("bravo", {"entry_zone": [[0,0],[1,0],[1,1]]})
        ids = self.loader.list_ids()
        self.assertEqual(ids, ["alpha", "bravo"])

    def test_load_nonexistent_raises(self):
        with self.assertRaises(FileNotFoundError):
            self.loader.load("does_not_exist")

    def test_delete(self):
        self.loader.save("to_delete", {"entry_zone": [[0,0],[1,0],[1,1]]})
        self.assertIn("to_delete", self.loader.list_ids())
        self.loader.delete("to_delete")
        self.assertNotIn("to_delete", self.loader.list_ids())

    def test_delete_nonexistent_raises(self):
        with self.assertRaises(FileNotFoundError):
            self.loader.delete("ghost")

    def test_load_all(self):
        self.loader.save("one", _sample_config())
        self.loader.save("two", _sample_config())
        all_data = self.loader.load_all()
        self.assertEqual(len(all_data), 2)
        self.assertIn("one", all_data)
        self.assertIn("two", all_data)

    def test_overwrite_existing(self):
        self.loader.save("overwrite_me", {"name": "v1", "entry_zone": [[0,0],[1,0],[1,1]]})
        self.loader.save("overwrite_me", {"name": "v2", "entry_zone": [[0,0],[1,0],[1,1]]})
        loaded = self.loader.load("overwrite_me")
        self.assertEqual(loaded["name"], "v2")

    def test_config_dir_property(self):
        self.assertEqual(self.loader.config_dir, self.tmp_path)

    def test_auto_creates_directory(self):
        new_dir = self.tmp_path / "subdir" / "nested"
        loader = ConfigLoader(new_dir)
        self.assertTrue(new_dir.exists())


# =========================================================================== #
# 4. IntersectionManager                                                       #
# =========================================================================== #

class TestIntersectionManager(unittest.TestCase):

    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmpdir.name)
        self.mgr = IntersectionManager(str(self.tmp_path))

    def tearDown(self):
        self._tmpdir.cleanup()

    # --- Save + Load -------------------------------------------------- #

    def test_save_and_get(self):
        data = _sample_config()
        cfg = self.mgr.save("main_st", data)
        self.assertIsInstance(cfg, IntersectionConfig)
        self.assertEqual(cfg.intersection_id, "main_st")
        self.assertEqual(cfg.name, "Test Intersection")
        self.assertIsNotNone(cfg.entry_zone)

    def test_get_after_load_one(self):
        # Write directly to disk, then load via manager
        _write_json(self.tmp_path, "oak_ave.json", _sample_config())
        cfg = self.mgr.load_one("oak_ave")
        self.assertEqual(cfg.intersection_id, "oak_ave")

    def test_load_all(self):
        _write_json(self.tmp_path, "a.json", _sample_config())
        _write_json(self.tmp_path, "b.json", _sample_config())
        result = self.mgr.load_all()
        self.assertEqual(len(result), 2)
        self.assertIn("a", result)
        self.assertIn("b", result)

    def test_list_ids(self):
        self.mgr.save("x", _sample_config())
        self.mgr.save("y", _sample_config())
        self.assertEqual(self.mgr.list_ids(), ["x", "y"])

    def test_list_available_ids(self):
        _write_json(self.tmp_path, "disk_only.json", _sample_config())
        self.assertIn("disk_only", self.mgr.list_available_ids())
        # Not yet loaded in memory
        self.assertNotIn("disk_only", self.mgr.list_ids())

    # --- Delete ------------------------------------------------------- #

    def test_delete(self):
        self.mgr.save("temp", _sample_config())
        self.assertIn("temp", self.mgr.list_ids())
        self.mgr.delete("temp")
        self.assertNotIn("temp", self.mgr.list_ids())
        self.assertNotIn("temp", self.mgr.list_available_ids())

    # --- Get errors --------------------------------------------------- #

    def test_get_unloaded_raises(self):
        with self.assertRaises(KeyError):
            self.mgr.get("not_loaded")

    # --- Validation errors -------------------------------------------- #

    def test_save_invalid_polygon_raises(self):
        bad = _sample_config()
        bad["entry_zone"] = [[0, 0]]  # only 1 vertex
        with self.assertRaises(PolygonValidationError):
            self.mgr.save("bad", bad)

    def test_load_all_skips_invalid(self):
        _write_json(self.tmp_path, "good.json", _sample_config())
        _write_json(self.tmp_path, "bad.json", {"entry_zone": "not a polygon"})
        result = self.mgr.load_all()
        self.assertEqual(len(result), 1)
        self.assertIn("good", result)

    # --- Empty zones -------------------------------------------------- #

    def test_empty_zone_is_none(self):
        data = _sample_config()
        data["left_exit_zone"] = []
        cfg = self.mgr.save("partial", data)
        self.assertIsNone(cfg.left_exit_zone)
        self.assertIsNotNone(cfg.entry_zone)

    # --- contains_point ----------------------------------------------- #

    def test_contains_point_inside_entry(self):
        self.mgr.save("test", _sample_config())
        # entry_zone: [100,300] → [300,480], centre ≈ (200, 390)
        self.assertTrue(self.mgr.contains_point("test", "entry_zone", (200, 390)))

    def test_contains_point_outside_entry(self):
        self.mgr.save("test", _sample_config())
        self.assertFalse(self.mgr.contains_point("test", "entry_zone", (50, 50)))

    def test_contains_point_empty_zone_returns_false(self):
        data = _sample_config()
        data["left_exit_zone"] = []
        self.mgr.save("test", data)
        self.assertFalse(self.mgr.contains_point("test", "left_exit_zone", (50, 50)))

    # --- classify_exit_zone ------------------------------------------- #

    def test_classify_left(self):
        self.mgr.save("test", _sample_config())
        # left_exit_zone: [0,0] → [90,290], centre ≈ (45, 145)
        self.assertEqual(self.mgr.classify_exit_zone("test", (45, 145)), "left")

    def test_classify_right(self):
        self.mgr.save("test", _sample_config())
        # right_exit_zone: [400,0] → [640,290], centre ≈ (520, 145)
        self.assertEqual(self.mgr.classify_exit_zone("test", (520, 145)), "right")

    def test_classify_straight(self):
        self.mgr.save("test", _sample_config())
        # straight_exit_zone: [100,0] → [300,290], centre ≈ (200, 145)
        self.assertEqual(self.mgr.classify_exit_zone("test", (200, 145)), "straight")

    def test_classify_none(self):
        self.mgr.save("test", _sample_config())
        # Far outside all zones
        self.assertIsNone(self.mgr.classify_exit_zone("test", (999, 999)))

    # --- Multi-intersection support ----------------------------------- #

    def test_multiple_intersections(self):
        cfg1 = _sample_config()
        cfg1["name"] = "Intersection A"
        cfg2 = _sample_config()
        cfg2["name"] = "Intersection B"
        cfg2["entry_zone"] = [[500, 500], [600, 500], [600, 600], [500, 600]]

        self.mgr.save("int_a", cfg1)
        self.mgr.save("int_b", cfg2)

        a = self.mgr.get("int_a")
        b = self.mgr.get("int_b")

        self.assertEqual(a.name, "Intersection A")
        self.assertEqual(b.name, "Intersection B")

        # Point in A's entry but not B's
        self.assertTrue(self.mgr.contains_point("int_a", "entry_zone", (200, 390)))
        self.assertFalse(self.mgr.contains_point("int_b", "entry_zone", (200, 390)))

        # Point in B's entry but not A's
        self.assertTrue(self.mgr.contains_point("int_b", "entry_zone", (550, 550)))
        self.assertFalse(self.mgr.contains_point("int_a", "entry_zone", (550, 550)))

    # --- to_dict roundtrip -------------------------------------------- #

    def test_to_dict_roundtrip(self):
        original = _sample_config()
        cfg = self.mgr.save("roundtrip", original)
        exported = cfg.to_dict()
        self.assertEqual(exported["name"], original["name"])
        for key in ZONE_KEYS:
            self.assertEqual(len(exported[key]), len(original[key]))

    # --- Metadata passthrough ----------------------------------------- #

    def test_extra_metadata_preserved(self):
        data = _sample_config()
        data["camera_id"] = "CAM-007"
        data["description"] = "North approach"
        cfg = self.mgr.save("meta_test", data)
        self.assertEqual(cfg.metadata["camera_id"], "CAM-007")
        self.assertEqual(cfg.metadata["description"], "North approach")

    # --- zone_names --------------------------------------------------- #

    def test_zone_names(self):
        cfg = self.mgr.save("full", _sample_config())
        names = cfg.zone_names()
        for key in ZONE_KEYS:
            self.assertIn(key, names)

    def test_zone_names_partial(self):
        data = _sample_config()
        data["left_exit_zone"] = []
        cfg = self.mgr.save("partial", data)
        names = cfg.zone_names()
        self.assertNotIn("left_exit_zone", names)
        self.assertIn("entry_zone", names)


# =========================================================================== #
# Entry point                                                                  #
# =========================================================================== #

if __name__ == "__main__":
    unittest.main(verbosity=2)
