"""Persistent, non-activating visual-model shadow run records."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

from .operations_acceptance import validate_shadow_release_report


UNAVAILABLE_STATES = {"unknown", "unavailable", "quality_bad", "stale"}


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ShadowReleaseStore:
    """Append observations to a shadow run without touching model activation."""

    def __init__(self, root: str | Path, clock: Callable[[], datetime] = _utc_now):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.clock = clock

    def _run_path(self, run_id: str) -> Path:
        normalized = str(run_id or "").strip()
        if not normalized or normalized != Path(normalized).name:
            raise ValueError("invalid shadow run id")
        return self.root / f"shadow-run-{normalized}.json"

    @staticmethod
    def _write(path: Path, payload: dict) -> None:
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def start(self, candidate_model: str, reference_model: str, operator: str, rollback_conditions: dict | None = None) -> dict:
        candidate = str(candidate_model or "").strip()
        reference = str(reference_model or "").strip()
        if not candidate or not reference:
            raise ValueError("candidate_model and reference_model are required")
        if candidate == reference:
            raise ValueError("shadow candidate must differ from the production reference model")
        run_id = uuid.uuid4().hex
        payload = {
            "schema_version": "visual-model-shadow-run.v1",
            "run_id": run_id,
            "status": "running",
            "candidate_model": candidate,
            "reference_model": reference,
            "started_at": self.clock().isoformat(),
            "ended_at": "",
            "operator": str(operator or "").strip(),
            "production_activation_requested": False,
            "rollback_conditions": {
                "min_agreement_rate": 0.95,
                "max_false_alarm_rate_delta": 0.05,
                "max_unavailable_rate_delta": 0.02,
                "min_sample_count": 1,
                **dict(rollback_conditions or {}),
            },
            "counters": {
                "sample_total": 0,
                "agreement_total": 0,
                "reference_false_alarm_total": 0,
                "candidate_false_alarm_total": 0,
                "reference_unavailable_total": 0,
                "candidate_unavailable_total": 0,
            },
            "strata": {},
            "updated_at": self.clock().isoformat(),
        }
        self._write(self._run_path(run_id), payload)
        return payload

    def get(self, run_id: str) -> dict:
        path = self._run_path(run_id)
        if not path.exists():
            raise ValueError("shadow run not found")
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}

    def list(self) -> list[dict]:
        items = []
        for path in self.root.glob("shadow-run-*.json"):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict):
                items.append(payload)
        return sorted(items, key=lambda item: str(item.get("started_at") or ""), reverse=True)

    @staticmethod
    def _stratum_key(observation: dict) -> str:
        return "|".join(
            str(observation.get(key) or "unknown").strip().lower() or "unknown"
            for key in ("room", "camera_id", "roi_type", "day_night", "load_mode")
        )

    def record_observations(self, run_id: str, observations: list[dict]) -> dict:
        payload = self.get(run_id)
        if payload.get("status") != "running":
            raise ValueError("shadow run is not accepting observations")
        counters = dict(payload.get("counters") or {})
        strata = dict(payload.get("strata") or {})
        accepted = 0
        for raw in observations or []:
            if not isinstance(raw, dict):
                continue
            reference_state = str(raw.get("reference_state") or "").strip().lower()
            candidate_state = str(raw.get("candidate_state") or "").strip().lower()
            if not reference_state or not candidate_state:
                continue
            accepted += 1
            counters["sample_total"] = int(counters.get("sample_total") or 0) + 1
            counters["agreement_total"] = int(counters.get("agreement_total") or 0) + int(reference_state == candidate_state)
            counters["reference_false_alarm_total"] = int(counters.get("reference_false_alarm_total") or 0) + int(raw.get("reference_false_alarm") is True)
            counters["candidate_false_alarm_total"] = int(counters.get("candidate_false_alarm_total") or 0) + int(raw.get("candidate_false_alarm") is True)
            counters["reference_unavailable_total"] = int(counters.get("reference_unavailable_total") or 0) + int(reference_state in UNAVAILABLE_STATES)
            counters["candidate_unavailable_total"] = int(counters.get("candidate_unavailable_total") or 0) + int(candidate_state in UNAVAILABLE_STATES)
            key = self._stratum_key(raw)
            bucket = dict(strata.get(key) or {"sample_total": 0, "agreement_total": 0})
            bucket["sample_total"] = int(bucket.get("sample_total") or 0) + 1
            bucket["agreement_total"] = int(bucket.get("agreement_total") or 0) + int(reference_state == candidate_state)
            bucket["agreement_rate"] = bucket["agreement_total"] / bucket["sample_total"]
            strata[key] = bucket
        payload["counters"] = counters
        payload["strata"] = strata
        payload["updated_at"] = self.clock().isoformat()
        self._write(self._run_path(run_id), payload)
        return {**payload, "accepted_observations": accepted}

    def complete(self, run_id: str, operator: str) -> dict:
        payload = self.get(run_id)
        if payload.get("status") != "running":
            raise ValueError("shadow run is already complete")
        counters = dict(payload.get("counters") or {})
        total = int(counters.get("sample_total") or 0)
        payload["ended_at"] = self.clock().isoformat()
        payload["completed_by"] = str(operator or "").strip()
        payload["statistics"] = {
            "sample_total": total,
            "agreement_rate": int(counters.get("agreement_total") or 0) / total if total else None,
            "false_alarm_rate_delta": (int(counters.get("candidate_false_alarm_total") or 0) - int(counters.get("reference_false_alarm_total") or 0)) / total if total else None,
            "unavailable_rate_delta": (int(counters.get("candidate_unavailable_total") or 0) - int(counters.get("reference_unavailable_total") or 0)) / total if total else None,
        }
        validation = validate_shadow_release_report(payload)
        payload["status"] = "completed"
        payload["validation"] = validation
        payload["promotion_action"] = validation["promotion_action"]
        payload["updated_at"] = self.clock().isoformat()
        self._write(self._run_path(run_id), payload)
        latest = self.root / "shadow-evaluation-report.json"
        self._write(latest, payload)
        validation_payload = {**validation, "source_report_path": str(latest), "validated_at": self.clock().isoformat()}
        self._write(self.root / "shadow-evaluation-validation-latest.json", validation_payload)
        return payload
