"""
intersection_manager.py — Configurable intersection zone management.

Provides the ``IntersectionManager`` class that loads, validates, stores,
and queries intersection ROI (Region of Interest) polygon definitions.

Zone types
----------
Each intersection configuration is a JSON object with these zone keys:

* ``entry_zone``   — broad polygon where vehicles are first activated.
* ``north_zone``   — polygon covering the North approach/departure leg.
* ``south_zone``   — polygon covering the South approach/departure leg.
* ``east_zone``    — polygon covering the East approach/departure leg.
* ``west_zone``    — polygon covering the West approach/departure leg.

Legacy keys (``left_exit_zone``, ``right_exit_zone``, ``straight_exit_zone``)
are accepted for backward compatibility but are not used in the new
entry/exit direction classifier.

Each zone value is a list of ``[x, y]`` coordinate pairs that define
a closed polygon.  Polygons with >= 3 vertices are valid.

Design
------
* **Code-free reconfiguration** — intersection layouts are pure JSON files
  on disk; no code change or restart is required.
* **Multi-intersection support** — each JSON file = one intersection,
  identified by its filename stem.
* **Polygon validation** — checks vertex count, numeric types.
* **Point-in-polygon queries** — ``contains_point(zone, point)`` uses
  the ray-casting algorithm.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np

from config.config_loader import ConfigLoader

logger = logging.getLogger(__name__)

# Zone keys expected in intersection configs (new directional model)
DIRECTIONAL_ZONE_KEYS = frozenset({
    "north_zone",
    "south_zone",
    "east_zone",
    "west_zone",
})

# Legacy zone keys (kept for backward compat)
LEGACY_ZONE_KEYS = frozenset({
    "entry_zone",
    "left_exit_zone",
    "right_exit_zone",
    "straight_exit_zone",
})

# All recognised zone keys
ZONE_KEYS = DIRECTIONAL_ZONE_KEYS | LEGACY_ZONE_KEYS

# Minimum number of vertices for a valid polygon
MIN_VERTICES = 3


# =========================================================================== #
# Data classes                                                                 #
# =========================================================================== #

@dataclass
class Polygon:
    """
    A closed polygon defined by an ordered list of ``(x, y)`` vertices.

    The polygon is stored as a numpy array of shape ``(N, 2)`` for
    efficient point-in-polygon testing.
    """
    points: np.ndarray  # shape (N, 2), dtype float64

    @property
    def num_vertices(self) -> int:
        return self.points.shape[0]

    def to_list(self) -> list[list[float]]:
        """Serialise back to ``[[x, y], ...]``."""
        return self.points.tolist()


@dataclass
class IntersectionConfig:
    """
    Validated, in-memory representation of a single intersection's zones.

    Attributes
    ----------
    intersection_id:
        Unique identifier (matches the JSON filename stem).
    name:
        Optional human-readable display name.
    entry_zone:
        Broad polygon defining the activation region.
    north_zone / south_zone / east_zone / west_zone:
        Polygons for the 4 approach/departure legs.
    left_exit_zone / right_exit_zone / straight_exit_zone:
        Legacy exit zones (backward compat).
    metadata:
        Any extra keys from the JSON that are not zone definitions.
    """
    intersection_id: str
    name: str = ""
    entry_zone: Optional[Polygon] = None
    # Directional zones (new model)
    north_zone: Optional[Polygon] = None
    south_zone: Optional[Polygon] = None
    east_zone: Optional[Polygon] = None
    west_zone: Optional[Polygon] = None
    # Legacy zones (backward compat)
    left_exit_zone: Optional[Polygon] = None
    right_exit_zone: Optional[Polygon] = None
    straight_exit_zone: Optional[Polygon] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def get_zone(self, zone_name: str) -> Optional[Polygon]:
        """Return the ``Polygon`` for a zone key, or ``None``."""
        return getattr(self, zone_name, None)

    def zone_names(self) -> list[str]:
        """Return list of zone keys that have a valid polygon."""
        return [k for k in ZONE_KEYS if getattr(self, k, None) is not None]

    def has_directional_zones(self) -> bool:
        """Check if this config has at least 2 directional zones."""
        count = sum(
            1 for k in DIRECTIONAL_ZONE_KEYS
            if getattr(self, k, None) is not None
        )
        return count >= 2

    def to_dict(self) -> dict[str, Any]:
        """Serialise back to JSON-ready dict."""
        data: dict[str, Any] = {}
        if self.name:
            data["name"] = self.name
        for key in ZONE_KEYS:
            poly: Optional[Polygon] = getattr(self, key, None)
            if poly is not None:
                data[key] = poly.to_list()
            else:
                data[key] = []
        data.update(self.metadata)
        return data


# =========================================================================== #
# Validation helpers                                                           #
# =========================================================================== #

class PolygonValidationError(ValueError):
    """Raised when a polygon definition fails validation."""
    pass


def validate_polygon(points_raw: Any, zone_name: str = "") -> Polygon:
    """
    Validate and convert a raw list of ``[x, y]`` pairs into a ``Polygon``.

    Checks performed
    -----------------
    1. Must be a non-empty list.
    2. Each vertex must be a 2-element numeric sequence.
    3. Must have at least ``MIN_VERTICES`` (3) distinct vertices.

    Parameters
    ----------
    points_raw:
        Raw value from JSON, expected to be ``[[x, y], ...]``.
    zone_name:
        Used only for error messages.

    Returns
    -------
    Polygon

    Raises
    ------
    PolygonValidationError
    """
    ctx = f" (zone '{zone_name}')" if zone_name else ""

    if not isinstance(points_raw, list):
        raise PolygonValidationError(
            f"Polygon{ctx} must be a list, got {type(points_raw).__name__}."
        )

    if len(points_raw) < MIN_VERTICES:
        raise PolygonValidationError(
            f"Polygon{ctx} must have at least {MIN_VERTICES} vertices, "
            f"got {len(points_raw)}."
        )

    parsed: list[list[float]] = []
    for i, vertex in enumerate(points_raw):
        if not isinstance(vertex, (list, tuple)) or len(vertex) != 2:
            raise PolygonValidationError(
                f"Vertex {i}{ctx} must be a [x, y] pair, got {vertex!r}."
            )
        try:
            x, y = float(vertex[0]), float(vertex[1])
        except (TypeError, ValueError) as exc:
            raise PolygonValidationError(
                f"Vertex {i}{ctx} contains non-numeric values: {vertex!r}."
            ) from exc
        parsed.append([x, y])

    arr = np.array(parsed, dtype=np.float64)
    return Polygon(points=arr)


def point_in_polygon(polygon: Polygon, point: tuple[float, float]) -> bool:
    """
    Ray-casting algorithm to test if *point* ``(x, y)`` is inside
    *polygon*.

    Works for concave and convex polygons.  The polygon is treated as
    closed (last vertex connects back to the first).

    Parameters
    ----------
    polygon:
        A validated ``Polygon`` object.
    point:
        ``(x, y)`` coordinate to test.

    Returns
    -------
    bool
        ``True`` if the point is inside the polygon.
    """
    x, y = point
    verts = polygon.points
    n = len(verts)
    inside = False

    j = n - 1
    for i in range(n):
        xi, yi = verts[i]
        xj, yj = verts[j]

        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi) + xi):
            inside = not inside
        j = i

    return inside


# =========================================================================== #
# IntersectionManager                                                          #
# =========================================================================== #

class IntersectionManager:
    """
    CRUD manager for intersection ROI configurations.

    Loads intersection JSON files from disk via ``ConfigLoader``,
    validates all polygon zones, and provides lookup + point-in-zone
    queries.

    Typical usage
    -------------
    >>> mgr = IntersectionManager()
    >>> mgr.load_all()               # discover and validate all files
    >>> cfg = mgr.get("main_st")     # retrieve by ID
    >>> mgr.classify_approach_zone("main_st", (300, 50))
    'North'

    Parameters
    ----------
    config_dir:
        Directory containing ``*.json`` intersection config files.
        If ``None``, uses the default ``backend/config/intersections/``.
    """

    def __init__(self, config_dir: str | None = None) -> None:
        self._loader = ConfigLoader(config_dir)
        self._intersections: dict[str, IntersectionConfig] = {}
        logger.info("IntersectionManager initialised.")

    # ------------------------------------------------------------------ #
    # Load operations                                                      #
    # ------------------------------------------------------------------ #

    def load_all(self) -> dict[str, IntersectionConfig]:
        """
        Discover and validate every ``*.json`` config file.

        Returns
        -------
        dict[str, IntersectionConfig]
            All successfully loaded intersections (invalid files are
            logged and skipped).
        """
        raw_all = self._loader.load_all()
        self._intersections.clear()

        for iid, raw in raw_all.items():
            try:
                cfg = self._parse_and_validate(iid, raw)
                self._intersections[iid] = cfg
            except PolygonValidationError as exc:
                logger.warning(
                    "Skipping intersection '%s': %s", iid, exc
                )

        logger.info("Loaded %d intersection(s).", len(self._intersections))
        return dict(self._intersections)

    def load_one(self, intersection_id: str) -> IntersectionConfig:
        """
        Load (or reload) a single intersection by ID.

        Raises
        ------
        FileNotFoundError
            If the config file does not exist.
        PolygonValidationError
            If any zone polygon is invalid.
        """
        raw = self._loader.load(intersection_id)
        cfg = self._parse_and_validate(intersection_id, raw)
        self._intersections[intersection_id] = cfg
        return cfg

    # ------------------------------------------------------------------ #
    # Save / Delete                                                        #
    # ------------------------------------------------------------------ #

    def save(
        self,
        intersection_id: str,
        data: dict[str, Any],
    ) -> IntersectionConfig:
        """
        Validate *data*, write to disk, and cache the result.

        Parameters
        ----------
        intersection_id:
            Unique ID (used as filename stem).
        data:
            Raw dict matching the intersection JSON schema.

        Returns
        -------
        IntersectionConfig
            The validated configuration.

        Raises
        ------
        PolygonValidationError
            If any zone polygon is invalid.
        """
        cfg = self._parse_and_validate(intersection_id, data)
        self._loader.save(intersection_id, data)
        self._intersections[intersection_id] = cfg
        return cfg

    def delete(self, intersection_id: str) -> None:
        """
        Delete an intersection config from disk and cache.

        Raises
        ------
        FileNotFoundError
        """
        self._loader.delete(intersection_id)
        self._intersections.pop(intersection_id, None)
        logger.info("Deleted intersection '%s'.", intersection_id)

    # ------------------------------------------------------------------ #
    # Query operations                                                     #
    # ------------------------------------------------------------------ #

    def get(self, intersection_id: str) -> IntersectionConfig:
        """
        Return a cached ``IntersectionConfig`` by ID.

        Raises
        ------
        KeyError
            If the intersection has not been loaded.
        """
        if intersection_id not in self._intersections:
            raise KeyError(
                f"Intersection '{intersection_id}' not loaded. "
                f"Call load_all() or load_one('{intersection_id}') first."
            )
        return self._intersections[intersection_id]

    def list_ids(self) -> list[str]:
        """Return sorted IDs of all currently loaded intersections."""
        return sorted(self._intersections.keys())

    def list_available_ids(self) -> list[str]:
        """Return sorted IDs of all config files on disk (even unloaded)."""
        return self._loader.list_ids()

    def contains_point(
        self,
        intersection_id: str,
        zone_name: str,
        point: tuple[float, float],
    ) -> bool:
        """
        Test whether *point* ``(x, y)`` falls inside a specific zone
        of a loaded intersection.

        Parameters
        ----------
        intersection_id:
            Must have been loaded via ``load_all()`` or ``load_one()``.
        zone_name:
            One of the recognised zone keys.
        point:
            ``(x, y)`` pixel coordinate (e.g. a vehicle centroid).

        Returns
        -------
        bool
        """
        cfg = self.get(intersection_id)
        poly = cfg.get_zone(zone_name)
        if poly is None:
            return False
        return point_in_polygon(poly, point)

    def classify_approach_zone(
        self,
        intersection_id: str,
        point: tuple[float, float],
    ) -> str | None:
        """
        Determine which directional approach zone *point* falls into.

        Returns
        -------
        str or None
            ``"North"``, ``"South"``, ``"East"``, ``"West"``, or ``None``
            if the point is not inside any directional zone.
        """
        zone_to_direction = {
            "north_zone": "North",
            "south_zone": "South",
            "east_zone": "East",
            "west_zone": "West",
        }
        for zone_name, direction in zone_to_direction.items():
            if self.contains_point(intersection_id, zone_name, point):
                return direction
        return None

    def classify_exit_zone(
        self,
        intersection_id: str,
        point: tuple[float, float],
    ) -> str | None:
        """
        Legacy method: determine which exit zone *point* falls into.

        Returns
        -------
        str or None
            ``"left"``, ``"right"``, ``"straight"``, or ``None`` if
            the point is not inside any exit zone.
        """
        zone_to_direction = {
            "left_exit_zone": "left",
            "right_exit_zone": "right",
            "straight_exit_zone": "straight",
        }
        for zone_name, direction in zone_to_direction.items():
            if self.contains_point(intersection_id, zone_name, point):
                return direction
        return None

    # ------------------------------------------------------------------ #
    # Private helpers                                                      #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _parse_and_validate(
        intersection_id: str,
        raw: dict[str, Any],
    ) -> IntersectionConfig:
        """Parse raw JSON dict into a validated ``IntersectionConfig``."""
        zones: dict[str, Optional[Polygon]] = {}
        metadata: dict[str, Any] = {}

        for key, value in raw.items():
            if key in ZONE_KEYS:
                if isinstance(value, list) and len(value) == 0:
                    zones[key] = None
                else:
                    zones[key] = validate_polygon(value, zone_name=key)
            elif key == "name":
                pass  # handled separately
            else:
                metadata[key] = value

        return IntersectionConfig(
            intersection_id=intersection_id,
            name=raw.get("name", ""),
            entry_zone=zones.get("entry_zone"),
            north_zone=zones.get("north_zone"),
            south_zone=zones.get("south_zone"),
            east_zone=zones.get("east_zone"),
            west_zone=zones.get("west_zone"),
            left_exit_zone=zones.get("left_exit_zone"),
            right_exit_zone=zones.get("right_exit_zone"),
            straight_exit_zone=zones.get("straight_exit_zone"),
            metadata=metadata,
        )
