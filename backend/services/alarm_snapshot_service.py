"""Persist still-image snapshots for alarms."""

from __future__ import annotations

import base64
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional


class AlarmSnapshotService:
    def __init__(self, base_dir: str = "./data/alarm_snapshots"):
        self.base_dir = Path(base_dir)

    def configure(self, base_dir: Optional[str] = None) -> None:
        if base_dir is not None:
            self.base_dir = Path(base_dir)

    def capture_for_alarm(self, alarm, camera_service) -> Dict[str, str]:
        if getattr(alarm, "source_type", "") != "camera" or not getattr(alarm, "source_id", ""):
            return {"status": "not_camera", "snapshot_path": "", "error": ""}

        snapshot = camera_service.capture_snapshot(alarm.source_id) if camera_service else None
        if not snapshot:
            return {"status": "snapshot_unavailable", "snapshot_path": "", "error": "snapshot_unavailable"}

        image_bytes = base64.b64decode(snapshot.encode("ascii"))
        date_dir = self.base_dir / datetime.now().strftime("%Y%m%d")
        date_dir.mkdir(parents=True, exist_ok=True)
        image_path = date_dir / f"{alarm.id}.jpg"
        image_path.write_bytes(image_bytes)
        return {"status": "captured", "snapshot_path": str(image_path), "error": ""}
