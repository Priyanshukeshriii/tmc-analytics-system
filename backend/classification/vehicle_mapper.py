"""
vehicle_mapper.py — Vehicle category grouping.

Maps fine-grained detector classes (e.g. 'car', 'bus', 'pickup') into
aggregated reporting categories ('Car Class', 'Truck Class', 'Two Wheeler')
for the final TMC tally.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal

logger = logging.getLogger(__name__)

# Aggregated reporting groups
VehicleGroup = Literal["Two Wheeler", "Car Class", "Truck Class", "Unknown"]


@dataclass
class GroupingResult:
    """The result of mapping a vehicle track to its reporting category."""
    track_id: int
    vehicle_group: VehicleGroup

    def to_dict(self) -> dict[str, int | str]:
        """Serialise for JSON / API output."""
        return {
            "track_id": self.track_id,
            "vehicle_group": self.vehicle_group,
        }


class VehicleMapper:
    """
    Stateless utility class to map raw detector labels to reporting groups.

    Mapping Rules
    -------------
    motorcycle    -> Two Wheeler
    car           -> Car Class
    auto_rickshaw -> Car Class
    truck         -> Truck Class
    bus           -> Truck Class
    pickup        -> Truck Class

    Typical usage
    -------------
    >>> res = VehicleMapper.map_vehicle(track_id=10, label="truck")
    >>> res.to_dict()
    {'track_id': 10, 'vehicle_group': 'Truck Class'}
    """

    _MAPPING: dict[str, VehicleGroup] = {
        "motorcycle": "Two Wheeler",
        "car": "Car Class",
        "auto_rickshaw": "Car Class",
        "truck": "Truck Class",
        "bus": "Truck Class",
        "pickup": "Truck Class",
    }

    @classmethod
    def get_group(cls, label: str) -> VehicleGroup:
        """
        Return the aggregated category for a given detector label.
        Case-insensitive. Returns 'Unknown' if the label is not mapped.
        """
        normalised_label = label.strip().lower()
        group = cls._MAPPING.get(normalised_label, "Unknown")
        
        if group == "Unknown":
            logger.debug("Unmapped vehicle label encountered: '%s'", label)
            
        return group

    @classmethod
    def map_vehicle(cls, track_id: int, label: str) -> GroupingResult:
        """
        Wrap the mapped category and track ID in a GroupingResult.
        """
        group = cls.get_group(label)
        return GroupingResult(track_id=track_id, vehicle_group=group)
