"""Pydantic request/response models for the API."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AnalyzeRequest(BaseModel):
    parcel_id: str = Field(..., description="Parcel id (OBJECTID_1) to analyze")
    setbacks: dict[str, float] | None = Field(
        default=None, description="Per-category buffer overrides in metres, e.g. {'wetland': 50}"
    )
    options: dict[str, bool] | None = Field(
        default=None, description="Option overrides, e.g. {'include_flood_500yr': true}"
    )
    carveouts: list[dict[str, Any]] | None = Field(
        default=None, description="GeoJSON polygons (WGS84) to exclude (carve out)"
    )
    restores: list[dict[str, Any]] | None = Field(
        default=None, description="GeoJSON polygons (WGS84) to add back (restore)"
    )
