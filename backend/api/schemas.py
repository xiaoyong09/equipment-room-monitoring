"""Pydantic request models for public API endpoints."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class CameraCreateRequest(BaseModel):
    name: str = ""
    ip: str = ""
    camera_type: str = "hikvision"
    username: str = "admin"
    password: str = ""
    room: str = ""
    location: str = ""
    rtsp_url: str = ""
    config: Dict[str, Any] = Field(default_factory=dict)


class CameraUpdateRequest(BaseModel):
    model_config = {"extra": "allow"}

    name: Optional[str] = None
    ip: Optional[str] = None
    port: Optional[int] = None
    camera_type: Optional[str] = None
    username: Optional[str] = None
    password: Optional[str] = None
    room: Optional[str] = None
    location: Optional[str] = None
    floor: Optional[str] = None
    is_enabled: Optional[bool] = None
    rtsp_url: Optional[str] = None
    config: Optional[Dict[str, Any]] = None
    rois: Optional[List[Dict[str, Any]]] = None
    indicators: Optional[List[Dict[str, Any]]] = None
    meters: Optional[List[Dict[str, Any]]] = None
    switches: Optional[List[Dict[str, Any]]] = None


class BulkCameraIdsRequest(BaseModel):
    camera_ids: List[str] = Field(default_factory=list)


class ConfigUpdateRequest(BaseModel):
    model_config = {"extra": "allow"}
