"""config package — Intersection ROI configuration management."""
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

__all__ = [
    "ConfigLoader",
    "IntersectionManager",
    "IntersectionConfig",
    "Polygon",
    "PolygonValidationError",
    "validate_polygon",
    "point_in_polygon",
    "ZONE_KEYS",
]
