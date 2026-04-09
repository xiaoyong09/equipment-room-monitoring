"""Annotation domain models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional


@dataclass
class AnnotationProject:
    id: str
    name: str
    description: str = ""
    labels: List[str] = field(default_factory=list)
    status: str = "active"
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "labels": list(self.labels),
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


@dataclass
class AnnotationBox:
    id: str
    item_id: str
    label: str
    x: float
    y: float
    width: float
    height: float
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "item_id": self.item_id,
            "label": self.label,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }


@dataclass
class AnnotationItem:
    id: str
    project_id: str
    camera_id: str = ""
    alarm_id: str = ""
    source_type: str = "manual"
    filename: str = ""
    image_path: str = ""
    status: str = "queued"
    reviewer: str = ""
    review_note: str = ""
    image_width: Optional[int] = None
    image_height: Optional[int] = None
    boxes: List[AnnotationBox] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "camera_id": self.camera_id,
            "alarm_id": self.alarm_id,
            "source_type": self.source_type,
            "filename": self.filename,
            "image_path": self.image_path,
            "status": self.status,
            "reviewer": self.reviewer,
            "review_note": self.review_note,
            "image_width": self.image_width,
            "image_height": self.image_height,
            "boxes": [box.to_dict() for box in self.boxes],
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
