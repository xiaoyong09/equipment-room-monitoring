"""Local annotation queue and review service."""

from __future__ import annotations

import base64
import json
import re
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from ..models.annotation import AnnotationBox, AnnotationItem, AnnotationProject
from ..models.camera import DEFAULT_CAMERA_DETECT_TYPES, normalize_detect_types, normalize_visual_label


ACTIVE_LEARNING_PROJECT_NAME = "Active learning review queue"


class AnnotationService:
    """Manages local annotation projects, queued samples, and reviewed boxes."""

    def __init__(self, db, assets_root: Optional[Path] = None):
        self.db = db
        self.assets_root = Path(assets_root or (Path(db.db_path).resolve().parent / "annotation-assets"))
        self.assets_root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _now() -> str:
        return datetime.now().isoformat()

    @staticmethod
    def _sanitize_filename(filename: str, fallback: str) -> str:
        candidate = str(filename or "").strip() or fallback
        cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", candidate).strip("-")
        return cleaned or fallback

    def _row_to_project(self, row: sqlite3.Row) -> AnnotationProject:
        return AnnotationProject(
            id=row["id"],
            name=row["name"],
            description=row["description"] or "",
            labels=normalize_detect_types(json.loads(row["labels"] or "[]")),
            status=row["status"] or "active",
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def _get_boxes(self, item_id: str) -> List[AnnotationBox]:
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, item_id, label, x, y, width, height, created_at, updated_at
                FROM annotation_boxes
                WHERE item_id = ?
                ORDER BY created_at
                """,
                (item_id,),
            )
            return [
                AnnotationBox(
                    id=row["id"],
                    item_id=row["item_id"],
                    label=row["label"],
                    x=float(row["x"]),
                    y=float(row["y"]),
                    width=float(row["width"]),
                    height=float(row["height"]),
                    created_at=datetime.fromisoformat(row["created_at"]),
                    updated_at=datetime.fromisoformat(row["updated_at"]),
                )
                for row in cursor.fetchall()
            ]

    def _row_to_item(self, row: sqlite3.Row) -> AnnotationItem:
        return AnnotationItem(
            id=row["id"],
            project_id=row["project_id"],
            camera_id=row["camera_id"] or "",
            alarm_id=row["alarm_id"] or "",
            source_type=row["source_type"] or "manual",
            filename=row["filename"] or "",
            image_path=row["image_path"],
            status=row["status"] or "queued",
            reviewer=row["reviewer"] or "",
            review_note=row["review_note"] or "",
            image_width=row["image_width"],
            image_height=row["image_height"],
            boxes=self._get_boxes(row["id"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def create_project(self, name: str, description: str = "", labels: Optional[List[str]] = None) -> AnnotationProject:
        project = AnnotationProject(
            id=str(uuid.uuid4()),
            name=str(name or "").strip(),
            description=str(description or "").strip(),
            labels=normalize_detect_types(labels),
        )
        now = self._now()
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO annotation_projects (id, name, description, labels, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project.id,
                    project.name,
                    project.description,
                    json.dumps(project.labels, ensure_ascii=False),
                    project.status,
                    now,
                    now,
                ),
            )
        return self.get_project(project.id)

    def list_projects(self) -> List[AnnotationProject]:
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, name, description, labels, status, created_at, updated_at
                FROM annotation_projects
                ORDER BY created_at DESC
                """
            )
            return [self._row_to_project(row) for row in cursor.fetchall()]

    def get_project(self, project_id: str) -> Optional[AnnotationProject]:
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, name, description, labels, status, created_at, updated_at
                FROM annotation_projects
                WHERE id = ?
                """,
                (project_id,),
            )
            row = cursor.fetchone()
            return self._row_to_project(row) if row else None

    def get_or_create_active_learning_project(self) -> AnnotationProject:
        for project in self.list_projects():
            if project.name == ACTIVE_LEARNING_PROJECT_NAME and project.status == "active":
                return project
        return self.create_project(
            name=ACTIVE_LEARNING_PROJECT_NAME,
            description="Automatically queued alarm-review samples. Human review is required before export.",
            labels=list(DEFAULT_CAMERA_DETECT_TYPES),
        )

    def find_item_by_alarm_id(self, alarm_id: str) -> Optional[AnnotationItem]:
        normalized_alarm_id = str(alarm_id or "").strip()
        if not normalized_alarm_id:
            return None
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, project_id, camera_id, alarm_id, source_type, filename, image_path, status, reviewer, review_note, image_width, image_height, created_at, updated_at
                FROM annotation_items
                WHERE alarm_id = ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (normalized_alarm_id,),
            )
            row = cursor.fetchone()
            return self._row_to_item(row) if row else None

    def enqueue_alarm_review_snapshot(
        self,
        *,
        alarm_id: str,
        camera_id: str,
        snapshot_path: str | Path,
    ) -> tuple[Optional[AnnotationItem], bool]:
        """Queue a reviewed alarm snapshot once; labels remain human-owned."""
        existing = self.find_item_by_alarm_id(alarm_id)
        if existing:
            return existing, False
        source_path = Path(snapshot_path)
        if not source_path.is_file():
            return None, False
        project = self.get_or_create_active_learning_project()
        item = self.enqueue_item(
            project_id=project.id,
            camera_id=str(camera_id or "").strip(),
            alarm_id=str(alarm_id or "").strip(),
            filename=f"alarm-{alarm_id}-{source_path.name}",
            image_bytes=source_path.read_bytes(),
            source_type="alarm_review_candidate",
        )
        return item, True

    def enqueue_item(
        self,
        project_id: str,
        camera_id: str = "",
        filename: str = "",
        image_bytes: bytes = b"",
        source_type: str = "manual",
        alarm_id: str = "",
        image_width: Optional[int] = None,
        image_height: Optional[int] = None,
    ) -> AnnotationItem:
        project = self.get_project(project_id)
        if not project:
            raise ValueError("annotation project not found")
        if not image_bytes:
            raise ValueError("image_bytes is required")

        item_id = str(uuid.uuid4())
        safe_filename = self._sanitize_filename(filename, f"{item_id}.jpg")
        target_path = self.assets_root / project_id / safe_filename
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(image_bytes)

        now = self._now()
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO annotation_items
                (id, project_id, camera_id, alarm_id, source_type, filename, image_path, status, reviewer, review_note, image_width, image_height, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', '', ?, ?, ?, ?)
                """,
                (
                    item_id,
                    project_id,
                    camera_id,
                    alarm_id,
                    source_type,
                    safe_filename,
                    str(target_path),
                    "queued",
                    image_width,
                    image_height,
                    now,
                    now,
                ),
            )
        return self.get_item(item_id)

    def enqueue_base64_snapshot(
        self,
        project_id: str,
        camera_id: str,
        image_base64: str,
        filename: str = "",
        source_type: str = "camera_snapshot",
    ) -> AnnotationItem:
        image_bytes = base64.b64decode((image_base64 or "").encode("ascii"))
        fallback_name = f"{camera_id or 'camera'}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.jpg"
        return self.enqueue_item(
            project_id=project_id,
            camera_id=camera_id,
            filename=filename or fallback_name,
            image_bytes=image_bytes,
            source_type=source_type,
        )

    def list_items(self, project_id: str = "", status: str = "") -> List[AnnotationItem]:
        filters = []
        params: List[str] = []
        if project_id:
            filters.append("project_id = ?")
            params.append(project_id)
        if status:
            filters.append("status = ?")
            params.append(status)
        where_clause = f"WHERE {' AND '.join(filters)}" if filters else ""
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"""
                SELECT id, project_id, camera_id, alarm_id, source_type, filename, image_path, status, reviewer, review_note, image_width, image_height, created_at, updated_at
                FROM annotation_items
                {where_clause}
                ORDER BY created_at DESC
                """,
                tuple(params),
            )
            return [self._row_to_item(row) for row in cursor.fetchall()]

    def get_item(self, item_id: str) -> Optional[AnnotationItem]:
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, project_id, camera_id, alarm_id, source_type, filename, image_path, status, reviewer, review_note, image_width, image_height, created_at, updated_at
                FROM annotation_items
                WHERE id = ?
                """,
                (item_id,),
            )
            row = cursor.fetchone()
            return self._row_to_item(row) if row else None

    def save_review(self, item_id: str, reviewer: str, status: str, boxes: List[dict], review_note: str = "") -> AnnotationItem:
        item = self.get_item(item_id)
        if not item:
            raise ValueError("annotation item not found")

        normalized_boxes = []
        for box in boxes or []:
            label = normalize_visual_label(box.get("label"))
            if not label:
                raise ValueError(f"unsupported annotation label: {box.get('label')}")
            normalized_boxes.append(
                AnnotationBox(
                    id=str(uuid.uuid4()),
                    item_id=item_id,
                    label=label,
                    x=float(box.get("x", 0)),
                    y=float(box.get("y", 0)),
                    width=float(box.get("width", 0)),
                    height=float(box.get("height", 0)),
                )
            )

        now = self._now()
        with self.db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM annotation_boxes WHERE item_id = ?", (item_id,))
            for box in normalized_boxes:
                cursor.execute(
                    """
                    INSERT INTO annotation_boxes (id, item_id, label, x, y, width, height, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        box.id,
                        box.item_id,
                        box.label,
                        box.x,
                        box.y,
                        box.width,
                        box.height,
                        now,
                        now,
                    ),
                )
            cursor.execute(
                """
                UPDATE annotation_items
                SET status = ?, reviewer = ?, review_note = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, reviewer, review_note, now, item_id),
            )
        return self.get_item(item_id)
