"""
api/endpoints/intersections.py — REST API for intersection CRUD.

Provides endpoints to list, get, create/update, and delete intersection
ROI configurations without modifying code or restarting the server.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from config.intersection_manager import (
    IntersectionManager,
    PolygonValidationError,
)

logger = logging.getLogger(__name__)
router = APIRouter()


# --------------------------------------------------------------------------- #
# Dependency: singleton IntersectionManager                                    #
# --------------------------------------------------------------------------- #

@lru_cache(maxsize=1)
def _get_manager() -> IntersectionManager:
    mgr = IntersectionManager()
    mgr.load_all()
    return mgr


def get_manager() -> IntersectionManager:
    return _get_manager()


# --------------------------------------------------------------------------- #
# Request / Response schemas                                                   #
# --------------------------------------------------------------------------- #

class IntersectionIn(BaseModel):
    """Request body for creating or updating an intersection."""
    name: str = ""
    entry_zone: list[list[float]] = []
    left_exit_zone: list[list[float]] = []
    right_exit_zone: list[list[float]] = []
    straight_exit_zone: list[list[float]] = []


class IntersectionOut(BaseModel):
    intersection_id: str
    name: str
    entry_zone: list[list[float]]
    left_exit_zone: list[list[float]]
    right_exit_zone: list[list[float]]
    straight_exit_zone: list[list[float]]


class PointQueryIn(BaseModel):
    x: float
    y: float


class PointQueryOut(BaseModel):
    intersection_id: str
    entry_zone: bool
    exit_direction: str | None


# --------------------------------------------------------------------------- #
# Endpoints                                                                    #
# --------------------------------------------------------------------------- #

@router.get(
    "/",
    response_model=list[str],
    summary="List all intersection IDs",
)
def list_intersections(mgr: IntersectionManager = Depends(get_manager)):
    return mgr.list_available_ids()


@router.get(
    "/{intersection_id}",
    response_model=IntersectionOut,
    summary="Get an intersection configuration",
)
def get_intersection(
    intersection_id: str,
    mgr: IntersectionManager = Depends(get_manager),
):
    try:
        cfg = mgr.load_one(intersection_id)
    except FileNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Intersection not found")
    d = cfg.to_dict()
    return IntersectionOut(intersection_id=intersection_id, **{k: d.get(k, []) for k in ["name", "entry_zone", "left_exit_zone", "right_exit_zone", "straight_exit_zone"]})


@router.put(
    "/{intersection_id}",
    response_model=IntersectionOut,
    summary="Create or update an intersection",
)
def save_intersection(
    intersection_id: str,
    body: IntersectionIn,
    mgr: IntersectionManager = Depends(get_manager),
):
    data = body.model_dump()
    try:
        cfg = mgr.save(intersection_id, data)
    except PolygonValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    d = cfg.to_dict()
    return IntersectionOut(intersection_id=intersection_id, **{k: d.get(k, []) for k in ["name", "entry_zone", "left_exit_zone", "right_exit_zone", "straight_exit_zone"]})


@router.delete(
    "/{intersection_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an intersection",
)
def delete_intersection(
    intersection_id: str,
    mgr: IntersectionManager = Depends(get_manager),
):
    try:
        mgr.delete(intersection_id)
    except FileNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Intersection not found")


@router.post(
    "/{intersection_id}/query",
    response_model=PointQueryOut,
    summary="Test which zone a point falls into",
)
def query_point(
    intersection_id: str,
    body: PointQueryIn,
    mgr: IntersectionManager = Depends(get_manager),
):
    try:
        cfg = mgr.get(intersection_id)
    except KeyError:
        try:
            mgr.load_one(intersection_id)
        except FileNotFoundError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Intersection not found")

    point = (body.x, body.y)
    in_entry = mgr.contains_point(intersection_id, "entry_zone", point)
    direction = mgr.classify_exit_zone(intersection_id, point)

    return PointQueryOut(
        intersection_id=intersection_id,
        entry_zone=in_entry,
        exit_direction=direction,
    )
