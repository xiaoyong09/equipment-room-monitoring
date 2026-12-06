"""Service layer for audio anomaly monitoring sources."""

from __future__ import annotations

from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Dict, List, Optional
import subprocess
import threading
import time
import uuid
import wave
import shutil

import numpy as np

from ..core.audio_anomaly import (
    build_baseline_profile,
    classify_audio_score,
    extract_audio_features,
    score_features_against_baseline,
)
from ..core.audio_autoencoder import (
    extract_log_mel_windows,
    load_autoencoder_model,
    save_autoencoder_model,
    score_windows_with_autoencoder,
    train_linear_autoencoder,
)
from ..models.alarm import create_sound_anomaly_alarm
from ..models.audio import AudioSource, AudioSourceStatus
from ..models.config import SystemConfig
from .database import DatabaseService


class AudioSourceService:
    AUDIO_SAMPLE_WIDTH_BYTES = 2
    AUDIO_BUFFER_SECONDS = 30
    ALARM_AUDIO_PREROLL_SECONDS = 10
    MIN_MONITOR_RMS = 1e-5
    MAX_MONITOR_CLIPPING_RATIO = 0.02
    FIELD_REQUIRED_OPERATING_CONDITIONS = frozenset(
        {
            "day",
            "night",
            "no_load",
            "full_load",
            "pump_start_stop",
            "fan_start_stop",
            "air_conditioner_start_stop",
            "normal_inspection",
        }
    )

    EDITABLE_FIELDS = {
        "name",
        "source_kind",
        "stream_url",
        "room",
        "location",
        "linked_camera_id",
        "is_enabled",
        "sample_rate",
        "channel_count",
        "warning_threshold",
        "critical_threshold",
        "consecutive_seconds",
        "smoothing_seconds",
        "maintenance_suppressed_until",
        "notes",
    }

    def __init__(self, db: DatabaseService, alarm_service, system_config: Optional[SystemConfig] = None):
        self.db = db
        self.alarm_service = alarm_service
        self.system_config = system_config or SystemConfig()
        self._monitoring_lock = threading.RLock()
        self._monitor_threads: Dict[str, threading.Thread] = {}
        self._monitor_stop_events: Dict[str, threading.Event] = {}
        self._monitor_states: Dict[str, Dict[str, Any]] = {}
        self._audio_buffers: Dict[str, Dict[str, Any]] = {}
        self._score_histories: Dict[str, List[tuple[float, float]]] = {}
        self._monitor_evidence_contexts: Dict[str, str] = {}
        self._monitor_completed_at: Dict[str, float] = {}
        self._baseline_capture_ids: set[str] = set()

    def _reset_monitor_evidence(self, source_id: str, reason: str = "") -> None:
        with self._monitoring_lock:
            self._score_histories.pop(source_id, None)
            self._audio_buffers.pop(source_id, None)
            self._monitor_completed_at.pop(source_id, None)
            state = self._monitor_states.setdefault(source_id, self._new_monitor_state(source_id))
            state.update(consecutive_abnormal_seconds=0.0, last_score=None, last_severity="unavailable",
                         last_error=reason, evidence_revision=int(state.get("evidence_revision", 0)) + 1)

    @staticmethod
    def _monitor_max_age(state: Dict[str, Any]) -> float:
        return max(15.0, float(state.get("interval_seconds") or 0) + float(state.get("sample_seconds") or 1) + 8.0)

    def _prepare_monitor_evidence(self, source: AudioSource, condition: str, profile: Dict[str, Any]) -> None:
        # A context change must not combine old baseline scores or different
        # devices/operating states into a single continuous sound anomaly.
        context = hashlib.sha256(json.dumps({"condition": condition, "profile": profile,
            "stream": self._resolve_stream_target(source)["resolved_stream_url"],
            "rate": source.sample_rate, "channels": source.channel_count,
            "warning": source.warning_threshold, "critical": source.critical_threshold,
            "smoothing": source.smoothing_seconds, "consecutive": source.consecutive_seconds},
            sort_keys=True, default=str, allow_nan=False).encode()).hexdigest()
        with self._monitoring_lock:
            previous = self._monitor_evidence_contexts.get(source.id)
            completed = self._monitor_completed_at.get(source.id)
            state = self._monitor_states.get(source.id) or {}
            expired = completed is not None and time.monotonic() - completed > self._monitor_max_age(state)
            if previous != context or expired:
                self._reset_monitor_evidence(source.id)
            self._monitor_evidence_contexts[source.id] = context

    def create_audio_source(
        self,
        *,
        name: str,
        source_kind: str = "rtsp",
        stream_url: str = "",
        room: str = "",
        location: str = "",
        linked_camera_id: str = "",
        is_enabled: bool = True,
        sample_rate: int = 16000,
        channel_count: int = 1,
        maintenance_suppressed_until: Optional[datetime] = None,
        notes: str = "",
    ) -> AudioSource:
        if not str(name or "").strip():
            raise ValueError("audio source name is required")
        source = AudioSource(
            id=str(uuid.uuid4()),
            name=str(name).strip(),
            source_kind=str(source_kind or "rtsp").strip() or "rtsp",
            stream_url=str(stream_url or "").strip(),
            room=str(room or "").strip(),
            location=str(location or "").strip(),
            linked_camera_id=str(linked_camera_id or "").strip(),
            is_enabled=bool(is_enabled),
            status=AudioSourceStatus.OFFLINE if is_enabled else AudioSourceStatus.DISABLED,
            sample_rate=int(sample_rate or 16000),
            channel_count=int(channel_count or 1),
            maintenance_suppressed_until=self._parse_maintenance_suppression(maintenance_suppressed_until),
            notes=str(notes or ""),
        )
        self.db.save_audio_source(source)
        return source

    def get_audio_source(self, source_id: str) -> Optional[AudioSource]:
        return self.db.get_audio_source(source_id)

    def get_all_audio_sources(self, room: Optional[str] = None) -> List[AudioSource]:
        return self.db.get_all_audio_sources(room=room)

    def update_audio_source(self, source_id: str, patch: Dict[str, Any]) -> Optional[AudioSource]:
        source = self.db.get_audio_source(source_id)
        if not source:
            return None
        sanitized = self._sanitize_update_patch(patch)
        context_fields = {"stream_url", "source_kind", "linked_camera_id", "sample_rate", "channel_count", "is_enabled",
                          "warning_threshold", "critical_threshold", "consecutive_seconds", "smoothing_seconds", "maintenance_suppressed_until"}
        changed = any(key in context_fields and getattr(source, key, None) != value for key, value in sanitized.items())
        for key, value in sanitized.items():
            if not hasattr(source, key):
                continue
            if key == "status":
                value = AudioSourceStatus(str(getattr(value, "value", value)))
            setattr(source, key, value)
        source.updated_at = datetime.now()
        if changed:
            self._reset_monitor_evidence(source_id, "audio_monitoring_context_changed")
            source.current_score = None
        if not source.is_enabled and source.status != AudioSourceStatus.DISABLED:
            source.status = AudioSourceStatus.DISABLED
        self.db.save_audio_source(source)
        return source

    @classmethod
    def _sanitize_update_patch(cls, patch: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        sanitized: Dict[str, Any] = {}
        for key, value in dict(patch or {}).items():
            if key not in cls.EDITABLE_FIELDS:
                continue
            if key in {"name", "source_kind", "stream_url", "room", "location", "linked_camera_id", "notes"}:
                sanitized[key] = str(value or "").strip()
            elif key == "is_enabled":
                sanitized[key] = bool(value)
            elif key in {"sample_rate", "channel_count"}:
                sanitized[key] = int(value or 0)
            elif key in {"warning_threshold", "critical_threshold"}:
                sanitized[key] = None if value in (None, "") else float(value)
            elif key in {"consecutive_seconds", "smoothing_seconds"}:
                sanitized[key] = float(value or 0.0)
            elif key == "maintenance_suppressed_until":
                sanitized[key] = cls._parse_maintenance_suppression(value)
            else:
                sanitized[key] = value
        return sanitized

    @staticmethod
    def _parse_maintenance_suppression(value: Any) -> Optional[datetime]:
        if value in (None, ""):
            return None
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.astimezone().replace(tzinfo=None) if parsed.tzinfo is not None else parsed

    @staticmethod
    def _is_maintenance_suppressed(source: AudioSource, occurred_at: Optional[datetime] = None) -> bool:
        until = getattr(source, "maintenance_suppressed_until", None)
        return bool(until and until > (occurred_at or datetime.now()))

    def delete_audio_source(self, source_id: str) -> bool:
        with self._monitoring_lock:
            self._audio_buffers.pop(source_id, None)
        return self.db.delete_audio_source(source_id)

    def build_stream_probe(self, source_id: str) -> Dict[str, Any]:
        source = self._require_source(source_id)
        stream_resolution = self._resolve_stream_target(source)
        command = self._build_capture_command(
            source,
            5,
            loglevel=None,
            stream_url=stream_resolution["resolved_stream_url"],
        )
        return {
            "status": "configured" if stream_resolution["resolved_stream_url"] else "missing_stream_url",
            "stream_url": stream_resolution["resolved_stream_url"],
            "configured_stream_url": stream_resolution["configured_stream_url"],
            "resolved_stream_url": stream_resolution["resolved_stream_url"],
            "stream_resolution": {
                "source": stream_resolution["source"],
                "linked_camera_id": stream_resolution["linked_camera_id"],
                "linked_camera_name": stream_resolution["linked_camera_name"],
                "attempted_sources": list(stream_resolution.get("attempted_sources") or []),
            },
            "command": command,
        }

    def test_stream(
        self,
        source_id: str,
        *,
        execute: bool = False,
        runner=None,
        timeout_seconds: int = 8,
    ) -> Dict[str, Any]:
        probe = self.build_stream_probe(source_id)
        source = self._require_source(source_id)
        probe["executed"] = False
        if not execute or probe["status"] != "configured":
            return probe

        run = runner or subprocess.run
        candidates = self._resolve_stream_candidates(source)
        attempted_streams: List[Dict[str, Any]] = []
        last_result: Optional[Dict[str, Any]] = None

        for candidate in candidates:
            command = self._build_capture_command(
                source,
                5,
                loglevel=None,
                stream_url=candidate["resolved_stream_url"],
            )
            try:
                completed = run(
                    command,
                    capture_output=True,
                    text=False,
                    timeout=max(1, int(timeout_seconds or 1)),
                    check=False,
                )
            except FileNotFoundError:
                result = {
                    **probe,
                    "status": "error",
                    "executed": True,
                    "returncode": None,
                    "diagnosis_code": "ffmpeg_not_found",
                    "diagnosis_summary": "系统未找到 ffmpeg，无法执行音频流检测。",
                    "audio_stream_present": False,
                    "signal_detected": False,
                    "recommendations": [
                        "确认部署目录或系统环境变量中已包含 ffmpeg，可先在命令行执行 ffmpeg -version 验证。",
                    ],
                    "stderr_excerpt": "ffmpeg_not_found",
                    "stdout_excerpt": "",
                    "resolved_stream_url": candidate["resolved_stream_url"],
                    "stream_resolution": self._stream_resolution_payload(candidate, candidates),
                }
                attempted_streams.append(self._build_attempted_stream_result(candidate, result))
                result["attempted_streams"] = attempted_streams
                self._persist_probe_result(source, result)
                return result
            except subprocess.TimeoutExpired as exc:
                diagnosis = {
                    "status": "timeout",
                    "diagnosis_code": "probe_timeout",
                    "diagnosis_summary": "音频流检测超时，系统在限定时间内未完成音频拉流。",
                    "audio_stream_present": False,
                    "signal_detected": False,
                    "recommendations": self._build_stream_probe_recommendations(
                        source,
                        "probe_timeout",
                        audio_stream_present=False,
                    ),
                    "stderr_excerpt": self._excerpt(exc.stderr),
                    "stdout_excerpt": self._excerpt(exc.stdout),
                }
                attempted_streams.append(self._build_attempted_stream_result(candidate, diagnosis))
                last_result = {
                    **probe,
                    **diagnosis,
                    "executed": True,
                    "returncode": None,
                    "resolved_stream_url": candidate["resolved_stream_url"],
                    "stream_resolution": self._stream_resolution_payload(candidate, candidates),
                }
                continue

            diagnosis = self._diagnose_stream_probe(source, completed)
            candidate_result = {
                **probe,
                "status": diagnosis["status"],
                "executed": True,
                "returncode": int(completed.returncode),
                **diagnosis,
                "stderr_excerpt": self._excerpt(completed.stderr),
                "stdout_excerpt": self._format_probe_stdout_excerpt(completed.stdout),
                "resolved_stream_url": candidate["resolved_stream_url"],
                "stream_resolution": self._stream_resolution_payload(candidate, candidates),
            }
            attempted_streams.append(self._build_attempted_stream_result(candidate, candidate_result))
            last_result = candidate_result
            if diagnosis["status"] == "ok":
                candidate_result["attempted_streams"] = attempted_streams
                self._persist_probe_result(source, candidate_result)
                return candidate_result

        if last_result is None:
            return probe
        last_result["attempted_streams"] = attempted_streams
        self._persist_probe_result(source, last_result)
        return last_result

    def capture_baseline_profile(
        self, source_id: str, **options,
    ) -> Dict[str, Any]:
        with self._monitoring_lock:
            if source_id in self._baseline_capture_ids:
                raise RuntimeError("baseline_capture_already_running")
            thread = self._monitor_threads.get(source_id)
            if thread and thread.is_alive():
                raise ValueError("请先停止此点位声音监测，再采集正常基线")
            self._baseline_capture_ids.add(source_id)
        try:
            return self._capture_baseline_profile_impl(source_id, **options)
        finally:
            with self._monitoring_lock:
                self._baseline_capture_ids.discard(source_id)

    def _capture_baseline_profile_impl(
        self,
        source_id: str,
        *,
        duration_seconds: int = 1800,
        window_seconds: float = 1.0,
        threshold_sigma: float = 3.0,
        min_samples: int = 1500,
        confirmed_normal: bool = True,
        operating_condition: str = "",
        coverage_tags: Optional[List[str]] = None,
        enforce_field_coverage: bool = False,
        required_operating_conditions: Optional[List[str]] = None,
        runner=None,
        timeout_seconds: Optional[int] = None,
    ) -> Dict[str, Any]:
        source = self._require_source(source_id)
        if not confirmed_normal:
            raise ValueError("baseline capture requires a confirmed-normal time period")
        self._baseline_required_conditions(source, required_operating_conditions)
        stream_resolution = self._resolve_stream_target(source)
        if not stream_resolution["resolved_stream_url"]:
            raise ValueError("audio stream url is required")

        duration = max(1, int(duration_seconds or 1))
        if duration > 7200 or duration * source.sample_rate * source.channel_count * 2 > 256 * 1024 * 1024:
            raise ValueError("baseline capture exceeds duration or size limit")
        if enforce_field_coverage and duration < 1800:
            raise ValueError("field baseline capture must cover at least 30 minutes")
        timeout = max(1, int(timeout_seconds or (duration + 8)))
        command = self._build_capture_command(source, duration)

        source.status = AudioSourceStatus.BASELINING
        source.baseline_status = "collecting"
        self._reset_monitor_evidence(source.id, "audio_monitoring_context_changed")
        source.current_score = None
        source.last_error = ""
        source.updated_at = datetime.now()
        self.db.save_audio_source(source)

        # The database writes its own revision timestamp; compare capture against
        # that persisted revision rather than the pre-save object timestamp.
        source = self._require_source(source_id)
        run = runner or subprocess.run
        try:
            completed = run(
                command,
                capture_output=True,
                text=False,
                timeout=timeout,
                check=False,
            )
        except FileNotFoundError as exc:
            self._mark_capture_failed(source, "ffmpeg_not_found")
            raise RuntimeError("ffmpeg_not_found") from exc
        except subprocess.TimeoutExpired as exc:
            message = self._excerpt(exc.stderr) or "ffmpeg capture timeout"
            self._mark_capture_failed(source, message)
            raise RuntimeError(message) from exc

        if int(completed.returncode) != 0:
            message = self._excerpt(completed.stderr) or self._excerpt(completed.stdout) or "ffmpeg capture failed"
            self._mark_capture_failed(source, message)
            raise RuntimeError(message)

        pcm = completed.stdout
        frame_bytes = 2 * source.channel_count
        if not isinstance(pcm, (bytes, bytearray)) or not pcm or len(pcm) % frame_bytes:
            self._mark_capture_failed(source, "baseline_pcm_alignment_invalid")
            raise ValueError("baseline_pcm_alignment_invalid")
        if len(pcm) > 256 * 1024 * 1024:
            self._mark_capture_failed(source, "baseline_audio_size_exceeded")
            raise ValueError("baseline_audio_size_exceeded")
        actual_duration = len(pcm) / (source.sample_rate * frame_bytes)
        rows = self._extract_feature_rows_from_pcm(
            pcm,
            sample_rate=source.sample_rate,
            channel_count=source.channel_count,
            window_seconds=window_seconds,
        )
        if not rows:
            self._mark_capture_failed(source, "no audio samples captured")
            raise ValueError("no audio samples captured")

        if self._require_source(source_id).updated_at != source.updated_at:
            raise RuntimeError("baseline_capture_context_changed")
        try:
            recording = self._save_normal_recording(source, bytes(pcm), operating_condition, duration)
        except OSError as exc:
            self._mark_capture_failed(source, "normal_recording_save_failed")
            raise RuntimeError("normal_recording_save_failed") from exc

        profile = self.update_baseline_profile(
            source_id,
            rows,
            threshold_sigma=threshold_sigma,
            min_samples=min_samples,
            operating_condition=operating_condition,
            confirmed_normal=True,
            coverage_tags=coverage_tags,
            enforce_field_coverage=enforce_field_coverage,
            required_operating_conditions=required_operating_conditions,
            capture_duration_seconds=min(duration, int(actual_duration)),
            normal_recording=recording,
        )
        updated = self._require_source(source_id)
        if profile.get("status") == "ready":
            updated.status = AudioSourceStatus.ONLINE if updated.is_enabled else AudioSourceStatus.DISABLED
            updated.last_error = ""
        elif profile.get("status") == "collecting":
            updated.status = AudioSourceStatus.BASELINING
            updated.last_error = "baseline_coverage_incomplete"
        else:
            updated.status = AudioSourceStatus.ERROR
            reasons = ((profile.get("quality") or {}).get("reasons") or [])
            updated.last_error = ",".join(reasons) or "baseline quality not ready"
        updated.updated_at = datetime.now()
        self.db.save_audio_source(updated)
        return profile

    def _normal_recording_root(self, source_id: str) -> Path:
        # IDs and condition names never become filesystem path components.
        key = hashlib.sha256(source_id.encode("utf-8")).hexdigest()
        return Path(self.system_config.log_path).resolve() / "audio-baselines" / key

    def _save_normal_recording(self, source: AudioSource, pcm: bytes, condition: str, requested: int) -> Dict[str, Any]:
        root = self._normal_recording_root(source.id)
        root.mkdir(parents=True, exist_ok=True)
        if sum(path.stat().st_size for path in root.glob("*.wav")) + len(pcm) + 44 > 1024 * 1024 * 1024:
            raise OSError("normal recording source storage limit exceeded; archive recordings before retry")
        recording_id = uuid.uuid4().hex
        target = root / f"{recording_id}.wav"
        temporary = root / f"{recording_id}.tmp"
        try:
            with wave.open(str(temporary), "wb") as output:
                output.setnchannels(source.channel_count)
                output.setsampwidth(2)
                output.setframerate(source.sample_rate)
                output.writeframes(pcm)
            temporary.replace(target)
            metadata = {
                "id": recording_id, "source_id": source.id, "source_name": source.name,
                "room": source.room, "location": source.location,
                "operating_condition": str(condition or "").strip(), "confirmed_normal": True,
                "captured_at": datetime.now().isoformat(), "sample_rate": source.sample_rate,
                "channel_count": source.channel_count, "requested_duration_seconds": requested,
                "actual_duration_seconds": len(pcm) / (2 * source.channel_count * source.sample_rate),
                "size_bytes": target.stat().st_size,
                "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "purpose": "normal_reference_not_field_acceptance",
            }
            (root / f"{recording_id}.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
            return metadata
        except OSError:
            temporary.unlink(missing_ok=True)
            target.unlink(missing_ok=True)
            raise

    def list_normal_recordings(self, source_id: str) -> List[Dict[str, Any]]:
        self._require_source(source_id)
        records = []
        for path in self._normal_recording_root(source_id).glob("*.json"):
            try:
                metadata = json.loads(path.read_text(encoding="utf-8"))
                recording_id = str(metadata.get("id") or "")
                if (metadata.get("source_id") == source_id and path.stem == recording_id
                        and len(recording_id) == 32 and all(c in "0123456789abcdef" for c in recording_id)):
                    metadata["audio_available"] = path.with_suffix(".wav").is_file()
                    records.append(metadata)
            except (OSError, ValueError, AttributeError):
                continue
        return sorted(records, key=lambda row: str(row.get("captured_at") or ""), reverse=True)

    def get_normal_recording_path(self, source_id: str, recording_id: str) -> Path:
        self._require_source(source_id)
        if len(recording_id) != 32 or any(c not in "0123456789abcdef" for c in recording_id):
            raise LookupError("Normal recording not found")
        root = self._normal_recording_root(source_id)
        path = (root / f"{recording_id}.wav").resolve()
        if path.parent != root.resolve() or not path.is_file():
            raise LookupError("Normal recording not found")
        try:
            metadata = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise LookupError("Normal recording metadata unavailable") from exc
        if (metadata.get("source_id") != source_id or metadata.get("id") != recording_id
                or metadata.get("sha256") != hashlib.sha256(path.read_bytes()).hexdigest()):
            raise ValueError("normal_recording_integrity_failed")
        return path

    def train_autoencoder_model(
        self,
        source_id: str,
        *,
        duration_seconds: int = 60,
        model_dir: Optional[str | Path] = None,
        runner=None,
        timeout_seconds: Optional[int] = None,
        threshold_sigma: float = 3.0,
        latent_dim: int = 8,
        min_samples: int = 3,
    ) -> Dict[str, Any]:
        source = self._require_source(source_id)
        stream_resolution = self._resolve_stream_target(source)
        if not stream_resolution["resolved_stream_url"]:
            raise ValueError("audio stream url is required")
        raw_pcm = self._capture_pcm_from_stream(
            source,
            duration_seconds=max(1, int(duration_seconds or 1)),
            runner=runner,
            timeout_seconds=timeout_seconds,
        )
        samples = self._samples_from_pcm(raw_pcm, channel_count=source.channel_count)
        windows = extract_log_mel_windows(samples, sample_rate=source.sample_rate)
        model = train_linear_autoencoder(
            windows,
            latent_dim=latent_dim,
            threshold_sigma=threshold_sigma,
            min_samples=min_samples,
        )
        if model.get("status") != "ready":
            reasons = ",".join((model.get("quality") or {}).get("reasons") or []) or "autoencoder training failed"
            self._mark_monitor_failed(source, reasons)
            raise ValueError(reasons)

        artifact_root = Path(model_dir) if model_dir is not None else Path(str(getattr(self.system_config, "log_path", "./logs"))) / "audio-models"
        model_path = artifact_root / f"{source.id}-autoencoder.npz"
        profile = save_autoencoder_model(model, model_path)
        profile["trained_at"] = datetime.now().isoformat()
        profile["sample_rate"] = int(source.sample_rate or 16000)
        profile["window_count"] = int(windows.shape[0])

        source.baseline_profile = {
            **dict(source.baseline_profile or {}),
            "autoencoder": profile,
        }
        source.baseline_status = "ready"
        self._reset_monitor_evidence(source.id, "audio_monitoring_context_changed")
        source.current_score = None
        source.warning_threshold = profile.get("warning_threshold")
        source.critical_threshold = profile.get("critical_threshold")
        source.status = AudioSourceStatus.ONLINE if source.is_enabled else AudioSourceStatus.DISABLED
        source.last_error = ""
        source.updated_at = datetime.now()
        self.db.save_audio_source(source)
        return profile

    def train_autoencoder_model_from_files(
        self,
        source_id: str,
        files: List[str | Path],
        *,
        model_dir: Optional[str | Path] = None,
        threshold_sigma: float = 3.0,
        latent_dim: int = 8,
        min_samples: int = 3,
    ) -> Dict[str, Any]:
        source = self._require_source(source_id)
        samples = self._samples_from_audio_files(files)
        windows = extract_log_mel_windows(samples, sample_rate=source.sample_rate)
        model = train_linear_autoencoder(
            windows,
            latent_dim=latent_dim,
            threshold_sigma=threshold_sigma,
            min_samples=min_samples,
        )
        if model.get("status") != "ready":
            reasons = ",".join((model.get("quality") or {}).get("reasons") or []) or "autoencoder training failed"
            self._mark_monitor_failed(source, reasons)
            raise ValueError(reasons)

        artifact_root = Path(model_dir) if model_dir is not None else Path(str(getattr(self.system_config, "log_path", "./logs"))) / "audio-models"
        model_path = artifact_root / f"{source.id}-offline-autoencoder.npz"
        profile = save_autoencoder_model(model, model_path)
        profile["trained_at"] = datetime.now().isoformat()
        profile["sample_rate"] = int(source.sample_rate or 16000)
        profile["window_count"] = int(windows.shape[0])
        profile["training_source"] = "offline_files"
        profile["file_count"] = len(list(files or []))

        source.baseline_profile = {
            **dict(source.baseline_profile or {}),
            "autoencoder": profile,
        }
        source.baseline_status = "ready"
        self._reset_monitor_evidence(source.id, "audio_monitoring_context_changed")
        source.current_score = None
        source.warning_threshold = profile.get("warning_threshold")
        source.critical_threshold = profile.get("critical_threshold")
        source.status = AudioSourceStatus.ONLINE if source.is_enabled else AudioSourceStatus.DISABLED
        source.last_error = ""
        source.updated_at = datetime.now()
        self.db.save_audio_source(source)
        return profile

    def update_baseline_profile(
        self,
        source_id: str,
        feature_rows: List[Dict[str, Any]],
        *,
        threshold_sigma: float = 3.0,
        min_samples: int = 3,
        operating_condition: str = "",
        confirmed_normal: bool = True,
        coverage_tags: Optional[List[str]] = None,
        enforce_field_coverage: bool = False,
        capture_duration_seconds: int = 0,
        normal_recording: Optional[Dict[str, Any]] = None,
        required_operating_conditions: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        source = self._require_source(source_id)
        if not confirmed_normal:
            raise ValueError("baseline update requires confirmed_normal=true")
        profile = build_baseline_profile(
            feature_rows,
            threshold_sigma=threshold_sigma,
            min_samples=min_samples,
        )
        condition = str(operating_condition or "").strip()
        capture_duration = max(0, int(capture_duration_seconds or 0))
        # Each operating condition is field evidence in its own right.  Store the
        # capture facts on the per-condition profile before aggregating it.
        profile["confirmed_normal"] = True
        profile["capture_duration_seconds"] = capture_duration
        if normal_recording is not None:
            profile["normal_recording"] = dict(normal_recording)
        required_coverage = self._baseline_required_conditions(source, required_operating_conditions)
        profile["field_coverage_enforced"] = bool(enforce_field_coverage)
        supplied_coverage = {str(item or "").strip() for item in (coverage_tags or []) if str(item or "").strip()}
        aggregate_coverage = set((source.baseline_profile or {}).get("coverage_tags") or []) | supplied_coverage
        aggregate = dict(source.baseline_profile or {})
        operating_profiles = dict(aggregate.get("operating_profiles") or {})
        if condition:
            operating_profiles[condition] = dict(profile)
        captured_conditions = set(operating_profiles)
        profile["coverage_tags"] = sorted(aggregate_coverage)
        profile["required_coverage_tags"] = sorted(required_coverage)
        profile["missing_coverage_tags"] = sorted(required_coverage - aggregate_coverage)
        profile["captured_operating_conditions"] = sorted(captured_conditions)
        profile["required_operating_conditions"] = sorted(required_coverage)
        profile["missing_operating_conditions"] = sorted(
            required_coverage - captured_conditions
        )
        profile["minimum_capture_minutes"] = 30
        profile["capture_duration_seconds"] = capture_duration
        insufficient_duration_conditions = sorted(
            name
            for name in required_coverage
            if int((operating_profiles.get(name) or {}).get("capture_duration_seconds") or 0) < 1800
        )
        profile["insufficient_duration_operating_conditions"] = insufficient_duration_conditions
        invalid_conditions = sorted(name for name in required_coverage if name in operating_profiles
            and ((operating_profiles[name].get("quality") or {}).get("ready") is False
                 or operating_profiles[name].get("status") == "failed"))
        profile["invalid_operating_conditions"] = invalid_conditions
        if enforce_field_coverage and (
            profile.get("missing_coverage_tags")
            or profile.get("missing_operating_conditions")
            or insufficient_duration_conditions
            or invalid_conditions
        ):
            profile["status"] = "collecting"
            reasons = profile.setdefault("quality", {}).setdefault("reasons", [])
            if profile.get("missing_coverage_tags"):
                reasons.append("baseline_coverage_incomplete")
            if profile.get("missing_operating_conditions"):
                reasons.append("operating_condition_baseline_incomplete")
            if insufficient_duration_conditions:
                reasons.append("baseline_duration_insufficient")
            if invalid_conditions:
                reasons.append("operating_condition_quality_failed")
        if condition:
            aggregate["operating_profiles"] = operating_profiles
            aggregate["active_condition"] = condition
            # Keep a usable top-level profile for existing integrations.
            aggregate.update(profile)
            source.baseline_profile = aggregate
        else:
            source.baseline_profile = profile
        source.baseline_status = str(profile.get("status") or "failed")
        self._reset_monitor_evidence(source.id, "audio_monitoring_context_changed")
        source.current_score = None
        source.warning_threshold = profile.get("warning_threshold")
        source.critical_threshold = profile.get("critical_threshold")
        source.updated_at = datetime.now()
        self.db.save_audio_source(source)
        return profile

    @classmethod
    def _baseline_required_conditions(cls, source: AudioSource, requested: Optional[List[str]]) -> set[str]:
        if requested is None:
            return set((source.baseline_profile or {}).get("required_operating_conditions") or cls.FIELD_REQUIRED_OPERATING_CONDITIONS)
        if (not isinstance(requested, list) or not 1 <= len(requested) <= 32
                or any(not isinstance(item, str) or not item.strip() or len(item.strip()) > 80 for item in requested)):
            raise ValueError("required_operating_conditions must contain 1 to 32 nonempty condition names")
        return {item.strip() for item in requested}

    @staticmethod
    def _select_baseline_profile(source: AudioSource, operating_condition: str = "") -> tuple[Dict[str, Any], str]:
        aggregate = dict(source.baseline_profile or {})
        condition = str(operating_condition or aggregate.get("active_condition") or "").strip()
        profiles = dict(aggregate.get("operating_profiles") or {})
        selected = profiles.get(condition) if condition else None
        if selected:
            profile = dict(selected)
            profile["baseline_selection"] = "operating_condition"
            return profile, condition
        # A trained aggregate autoencoder is valid as a conservative fallback
        # when a field condition has not yet received its own profile. Keep the
        # selection explicit so the UI and acceptance report cannot mislabel it.
        aggregate_autoencoder = dict(aggregate.get("autoencoder") or {})
        if condition and aggregate_autoencoder.get("status") == "ready" and aggregate_autoencoder.get("model_path"):
            aggregate["baseline_selection"] = "aggregate_fallback"
            aggregate["fallback_from_condition"] = condition
            return aggregate, "aggregate_fallback"
        return dict(aggregate), ""

    @staticmethod
    def _frequency_band_features(samples: np.ndarray, sample_rate: int, rules: Any) -> Dict[str, Any]:
        if not isinstance(rules, list) or not rules or samples.size == 0:
            return {}
        centered = samples.astype(np.float32) - float(np.mean(samples))
        spectrum = np.square(np.abs(np.fft.rfft(centered * np.hanning(centered.size))))
        frequencies = np.fft.rfftfreq(centered.size, d=1.0 / float(sample_rate))
        total = max(float(np.sum(spectrum)), 1e-9)
        ratios: Dict[str, float] = {}
        violations: List[str] = []
        for index, rule in enumerate(rules):
            if not isinstance(rule, dict):
                continue
            try:
                low = max(0.0, float(rule.get("low_hz", 0.0)))
                high = max(low, float(rule.get("high_hz", low)))
            except (TypeError, ValueError):
                continue
            if high <= low:
                continue
            name = str(rule.get("name") or f"band_{index}").strip()
            ratio = float(np.sum(spectrum[(frequencies >= low) & (frequencies < high)]) / total)
            ratios[name] = ratio
            maximum = rule.get("max_ratio")
            minimum = rule.get("min_ratio")
            if (maximum is not None and ratio > float(maximum)) or (minimum is not None and ratio < float(minimum)):
                violations.append(name)
        return {"frequency_band_ratios": ratios, "frequency_band_violations": violations}

    @staticmethod
    def _harmonic_features(samples: np.ndarray, sample_rate: int, rules: Any) -> Dict[str, Any]:
        if not isinstance(rules, list) or not rules or samples.size == 0:
            return {}
        centered = samples.astype(np.float32) - float(np.mean(samples))
        spectrum = np.square(np.abs(np.fft.rfft(centered * np.hanning(centered.size))))
        frequencies = np.fft.rfftfreq(centered.size, d=1.0 / float(sample_rate))
        total = max(float(np.sum(spectrum)), 1e-9)
        ratios: Dict[str, float] = {}
        violations: List[str] = []
        for index, rule in enumerate(rules):
            if not isinstance(rule, dict):
                continue
            try:
                fundamental = float(rule.get("fundamental_hz", 0.0))
                count = max(1, int(rule.get("harmonic_count", 3) or 3))
                bandwidth = max(1.0, float(rule.get("bandwidth_hz", 20.0) or 20.0))
            except (TypeError, ValueError):
                continue
            if fundamental <= 0.0:
                continue
            name = str(rule.get("name") or f"harmonic_{index}").strip()
            harmonic_energy = 0.0
            for harmonic in range(1, count + 1):
                center = fundamental * harmonic
                harmonic_energy += float(np.sum(spectrum[np.abs(frequencies - center) <= bandwidth]))
            ratio = harmonic_energy / total
            ratios[name] = ratio
            maximum = rule.get("max_ratio")
            minimum = rule.get("min_ratio")
            if (maximum is not None and ratio > float(maximum)) or (minimum is not None and ratio < float(minimum)):
                violations.append(name)
        return {"harmonic_ratios": ratios, "harmonic_violations": violations}

    def record_score(
        self,
        source_id: str,
        *,
        score: Optional[float] = None,
        features: Optional[Dict[str, Any]] = None,
        occurred_at: Optional[datetime] = None,
        allow_alarm: bool = True,
        raw_pcm: Optional[bytes] = None,
        pre_roll_pcm: Optional[bytes] = None,
        post_roll_pcm: Optional[bytes] = None,
        persist_audio_clip: bool = True,
        warning_threshold: Optional[float] = None,
        critical_threshold: Optional[float] = None,
    ) -> Dict[str, Any]:
        source = self._require_source(source_id)
        feature_payload = dict(features or {})
        anomaly_score = float(score) if score is not None else score_features_against_baseline(
            feature_payload,
            source.baseline_profile,
        )
        if not math.isfinite(anomaly_score):
            raise ValueError("audio_score_not_finite")
        effective_warning = source.warning_threshold if warning_threshold is None else warning_threshold
        effective_critical = source.critical_threshold if critical_threshold is None else critical_threshold
        severity = classify_audio_score(anomaly_score, effective_warning, effective_critical)
        occurred = occurred_at or datetime.now()
        maintenance_suppressed = self._is_maintenance_suppressed(source, occurred)
        feature_payload["maintenance_suppressed"] = maintenance_suppressed

        source.current_score = anomaly_score
        source.last_score_at = occurred
        source.status = AudioSourceStatus.ONLINE if source.is_enabled else AudioSourceStatus.DISABLED
        source.last_error = ""
        self.db.save_audio_source(source)

        alarm_created = False
        alarm_payload = None
        should_alarm = (
            allow_alarm
            and
            source.is_enabled
            and source.baseline_status == "ready"
            and severity in {"warning", "critical"}
            and not maintenance_suppressed
        )
        if should_alarm and self.alarm_service:
            alarm = create_sound_anomaly_alarm(
                source,
                anomaly_score=anomaly_score,
                warning_threshold=effective_warning,
                critical_threshold=effective_critical,
                severity=severity,
                features=feature_payload,
                occurred_at=source.last_score_at,
            )
            cooldown = max(0, int(getattr(self.system_config, "alarm_cooldown", 300) or 0))
            alarm_created = bool(self.alarm_service.create_alarm(alarm, cooldown=cooldown, dedupe_open=True))
            target_alarm = alarm
            if not alarm_created and self.alarm_service:
                existing_alarm = self.alarm_service.get_open_alarm_for(alarm)
                if existing_alarm:
                    target_alarm = existing_alarm
            if persist_audio_clip:
                clip_saved = self._attach_alarm_audio_clip(
                    source,
                    target_alarm,
                    pre_roll_pcm=pre_roll_pcm,
                    current_pcm=raw_pcm,
                    post_roll_pcm=post_roll_pcm,
                )
                if not clip_saved:
                    target_alarm.data["audio_clip_status"] = "unavailable"
                self.db.save_alarm(target_alarm)
            alarm_payload = target_alarm.to_dict()

        return {
            "source_id": source.id,
            "anomaly_score": anomaly_score,
            "severity": severity,
            "alarm_created": alarm_created,
            "alarm": alarm_payload,
            "warning_threshold": effective_warning,
            "critical_threshold": effective_critical,
            "maintenance_suppressed": maintenance_suppressed,
            "source": source.to_dict(),
        }

    def monitor_once(
        self, source_id: str, *, duration_seconds: int = 1, window_seconds: float = 1.0,
        runner=None, timeout_seconds: Optional[int] = None, operating_condition: str = "",
    ) -> Dict[str, Any]:
        try:
            return self._monitor_once_impl(source_id, duration_seconds=duration_seconds, window_seconds=window_seconds,
                runner=runner, timeout_seconds=timeout_seconds, operating_condition=operating_condition)
        except Exception as exc:
            source = self.db.get_audio_source(source_id)
            if source:
                self._mark_monitor_failed(source, str(exc))
            raise

    def _monitor_once_impl(
        self,
        source_id: str,
        *,
        duration_seconds: int = 1,
        window_seconds: float = 1.0,
        runner=None,
        timeout_seconds: Optional[int] = None,
        operating_condition: str = "",
    ) -> Dict[str, Any]:
        source = self._require_source(source_id)
        try:
            self._validate_monitorable_source(source)
        except Exception as exc:
            self._mark_monitor_failed(source, str(exc))
            raise
        duration = max(1, int(duration_seconds or 1))
        baseline_profile, selected_condition = self._select_baseline_profile(source, operating_condition)
        requested_condition = str(operating_condition or (source.baseline_profile or {}).get("active_condition") or "").strip()
        self._prepare_monitor_evidence(source, selected_condition or requested_condition, baseline_profile)
        with self._monitoring_lock:
            evidence_revision = self._monitor_states[source_id].get("evidence_revision", 0)
        capture_started = time.monotonic()
        pre_roll_pcm = self._get_buffer_tail(
            source.id,
            self._audio_duration_to_bytes(source, self._audio_preroll_seconds()),
        )
        try:
            raw_pcm = self._capture_pcm_from_stream(
                source, duration_seconds=duration, runner=runner, timeout_seconds=timeout_seconds)
            frame_bytes = self.AUDIO_SAMPLE_WIDTH_BYTES * max(1, int(source.channel_count))
            if not isinstance(raw_pcm, bytes) or len(raw_pcm) % frame_bytes:
                raise ValueError("invalid_audio_pcm_alignment")
            observed_seconds = min(float(duration), len(raw_pcm) / (frame_bytes * max(1, int(source.sample_rate))))
            if time.monotonic() - capture_started > duration + 8:
                raise ValueError("audio_capture_result_stale")
        except Exception as exc:
            self._mark_monitor_failed(source, str(exc))
            raise
        signal_features = extract_audio_features(
            self._samples_from_pcm(raw_pcm, channel_count=source.channel_count),
            sample_rate=source.sample_rate,
        )
        if float(signal_features.get("rms", 0.0) or 0.0) < self.MIN_MONITOR_RMS:
            signal_status = "no_signal" if float(signal_features.get("peak", 0.0) or 0.0) <= 1e-9 else "low_energy"
            self._append_audio_buffer(source, raw_pcm)
            self._mark_monitor_signal_unavailable(source, f"audio_{signal_status}")
            with self._monitoring_lock:
                state = self._monitor_states.setdefault(source_id, self._new_monitor_state(source_id))
                state.update(
                    {
                        "last_checked_at": datetime.now().isoformat(),
                        "last_severity": "unavailable",
                        "last_score": None,
                        "consecutive_abnormal_seconds": 0.0,
                        "last_error": f"audio_{signal_status}",
                    }
                )
                self._score_histories.pop(source_id, None)
            return {
                "source_id": source.id,
                "anomaly_score": None,
                "severity": "unavailable",
                "alarm_created": False,
                "alarm": None,
                "signal_status": signal_status,
                "features": signal_features,
                "monitoring": self.get_monitoring_status(source_id),
            }

        clipping_ratio = float(signal_features.get("clipping_ratio", 0.0) or 0.0)
        if clipping_ratio >= self.MAX_MONITOR_CLIPPING_RATIO:
            self._append_audio_buffer(source, raw_pcm)
            self._mark_monitor_signal_unavailable(source, "audio_signal_clipped")
            with self._monitoring_lock:
                state = self._monitor_states.setdefault(source_id, self._new_monitor_state(source_id))
                state.update(
                    {
                        "last_checked_at": datetime.now().isoformat(),
                        "last_severity": "unavailable",
                        "last_score": None,
                        "consecutive_abnormal_seconds": 0.0,
                        "last_error": "audio_signal_clipped",
                    }
                )
                self._score_histories.pop(source_id, None)
            return {
                "source_id": source.id,
                "anomaly_score": None,
                "severity": "unavailable",
                "alarm_created": False,
                "alarm": None,
                "signal_status": "clipped",
                "features": signal_features,
                "monitoring": self.get_monitoring_status(source_id),
            }

        if requested_condition and not selected_condition:
            self._append_audio_buffer(source, raw_pcm)
            self._mark_monitor_signal_unavailable(source, "operating_condition_baseline_missing")
            with self._monitoring_lock:
                state = self._monitor_states.setdefault(source_id, self._new_monitor_state(source_id))
                state.update(
                    {
                        "last_checked_at": datetime.now().isoformat(),
                        "last_severity": "unavailable",
                        "last_score": None,
                        "consecutive_abnormal_seconds": 0.0,
                        "last_error": "operating_condition_baseline_missing",
                    }
                )
                self._score_histories.pop(source_id, None)
            return {
                "source_id": source.id,
                "anomaly_score": None,
                "severity": "unavailable",
                "alarm_created": False,
                "alarm": None,
                "signal_status": "baseline_missing",
                "operating_condition": requested_condition,
                "features": signal_features,
                "monitoring": self.get_monitoring_status(source_id),
            }
        autoencoder_profile = dict((baseline_profile or {}).get("autoencoder") or {})
        if baseline_profile.get("status", "ready") != "ready" or not baseline_profile.get("quality", {}).get("ready", True):
            self._mark_monitor_failed(source, "selected_audio_baseline_not_ready")
            raise ValueError("selected_audio_baseline_not_ready")
        if autoencoder_profile.get("status") == "ready" and autoencoder_profile.get("model_path"):
            instant_score, feature_payload, _severity = self._score_autoencoder_monitor_window(
                source,
                autoencoder_profile,
                raw_pcm=raw_pcm,
            )
        else:
            rows = self._extract_feature_rows_from_pcm(
                raw_pcm,
                sample_rate=source.sample_rate,
                channel_count=source.channel_count,
                window_seconds=window_seconds,
            )
            if not rows:
                self._mark_monitor_failed(source, "no audio samples captured")
                raise ValueError("no audio samples captured")
            scored_rows = [
                (score_features_against_baseline(row, baseline_profile), row)
                for row in rows
            ]
            scores = np.asarray([item[0] for item in scored_rows], dtype=float)
            warning_threshold = baseline_profile.get("warning_threshold", source.warning_threshold)
            abnormal_ratio = float(np.mean(scores >= float(warning_threshold))) if warning_threshold is not None else 0.0
            percentile_score = float(np.percentile(scores, 90)) if scores.size else 0.0
            _selected_score, feature_payload = min(scored_rows, key=lambda item: abs(float(item[0]) - percentile_score))
            instant_score = percentile_score
            feature_payload = {
                **feature_payload,
                "window_count": len(rows),
                "score_method": "feature_baseline",
                "window_scores": [round(float(value), 4) for value in scores.tolist()],
                "abnormal_window_ratio": abnormal_ratio,
                "required_abnormal_window_ratio": max(0.0, min(1.0, float(baseline_profile.get("abnormal_window_ratio_threshold", 0.5) or 0.5))),
            }
        current_source = self._require_source(source_id)
        if time.monotonic() - capture_started > duration + 8:
            raise ValueError("audio_capture_result_stale")
        with self._monitoring_lock:
            if (self._monitor_states.get(source_id, {}).get("evidence_revision", 0) != evidence_revision
                    or current_source.updated_at != source.updated_at):
                raise ValueError("audio_monitoring_context_changed")
        anomaly_score, smoothing_window_count = self._smooth_monitor_score(
            source,
            float(instant_score),
        )
        feature_payload = {
            **feature_payload,
            "observed_audio_seconds": observed_seconds,
            "requested_audio_seconds": duration,
            "continuity_scope": "sampled_audio_only",
            "signal_rms": float(signal_features.get("rms", 0.0) or 0.0),
            "instant_score": float(instant_score),
            "smoothed_score": anomaly_score,
            "smoothing_window_count": smoothing_window_count,
            "operating_condition": selected_condition,
            "baseline_selection": baseline_profile.get("baseline_selection", "aggregate"),
            "fallback_from_condition": baseline_profile.get("fallback_from_condition", ""),
            **self._frequency_band_features(
                self._samples_from_pcm(raw_pcm, channel_count=source.channel_count),
                source.sample_rate,
                baseline_profile.get("frequency_band_rules"),
            ),
            **self._harmonic_features(
                self._samples_from_pcm(raw_pcm, channel_count=source.channel_count),
                source.sample_rate,
                baseline_profile.get("harmonic_rules"),
            ),
        }
        effective_warning = baseline_profile.get("warning_threshold", source.warning_threshold)
        effective_critical = baseline_profile.get("critical_threshold", source.critical_threshold)
        severity = classify_audio_score(anomaly_score, effective_warning, effective_critical)
        window_ratio = float(feature_payload.get("abnormal_window_ratio", 1.0) or 0.0)
        required_window_ratio = float(feature_payload.get("required_abnormal_window_ratio", 0.0) or 0.0)
        rule_violations = list(feature_payload.get("frequency_band_violations") or []) + list(feature_payload.get("harmonic_violations") or [])
        rule_confirmed = bool(rule_violations)
        if rule_confirmed and severity == "normal":
            severity = str(baseline_profile.get("frequency_rule_severity") or "warning").strip().lower()
            if severity not in {"warning", "critical"}:
                severity = "warning"
        window_confirmed = window_ratio >= required_window_ratio or rule_confirmed
        if severity in {"warning", "critical"} and not window_confirmed:
            severity = "normal"
        feature_payload["window_abnormality_confirmed"] = window_confirmed
        feature_payload["rule_violation_confirmed"] = rule_confirmed
        feature_payload["audio_rule_violations"] = rule_violations
        is_abnormal = severity in {"warning", "critical"}
        maintenance_suppressed = self._is_maintenance_suppressed(source)
        feature_payload["maintenance_suppressed"] = maintenance_suppressed
        with self._monitoring_lock:
            state = self._monitor_states.setdefault(source_id, self._new_monitor_state(source_id))
            previous_seconds = float(state.get("consecutive_abnormal_seconds", 0.0) or 0.0)
            consecutive_seconds = previous_seconds + observed_seconds if is_abnormal and not maintenance_suppressed else 0.0
            state.update(
                {
                    "last_checked_at": datetime.now().isoformat(),
                    "last_severity": severity,
                    "last_score": float(anomaly_score),
                    "consecutive_abnormal_seconds": consecutive_seconds,
                    "last_error": "",
                }
            )

        alarm_allowed = (
            is_abnormal
            and not maintenance_suppressed
            and consecutive_seconds >= max(0.0, float(source.consecutive_seconds or 0.0))
        )
        score_result = self.record_score(
            source_id,
            score=anomaly_score,
            features=feature_payload,
            allow_alarm=alarm_allowed,
            raw_pcm=raw_pcm,
            pre_roll_pcm=pre_roll_pcm,
            persist_audio_clip=True,
            warning_threshold=effective_warning,
            critical_threshold=effective_critical,
        )
        with self._monitoring_lock:
            self._monitor_completed_at[source_id] = time.monotonic()
        if score_result.get("alarm_created") and score_result.get("alarm"):
            self._append_audio_buffer(source, raw_pcm)
            post_roll_seconds = self._audio_postroll_seconds()
            post_roll_pcm = b""
            post_roll_error = ""
            if post_roll_seconds > 0:
                try:
                    post_roll_pcm = self._capture_pcm_from_stream(
                        source,
                        duration_seconds=post_roll_seconds,
                        runner=runner,
                        timeout_seconds=(timeout_seconds or post_roll_seconds) + max(8, post_roll_seconds),
                    )
                    self._append_audio_buffer(source, post_roll_pcm)
                except Exception as exc:
                    post_roll_error = self._excerpt(str(exc))
            if post_roll_pcm or post_roll_error:
                clip_saved = self._save_alarm_audio_clip(
                    source,
                    str(score_result["alarm"].get("id", "")),
                    pre_roll_pcm=pre_roll_pcm,
                    current_pcm=raw_pcm,
                    post_roll_pcm=post_roll_pcm,
                    post_roll_error=post_roll_error,
                )
                if not clip_saved and isinstance(score_result.get("alarm"), dict):
                    score_result["alarm"]["data"] = {
                        **dict(score_result["alarm"].get("data") or {}),
                        "audio_clip_status": "unavailable",
                    }
                elif post_roll_error and isinstance(score_result.get("alarm"), dict):
                    score_result["alarm"]["data"] = {
                        **dict(score_result["alarm"].get("data") or {}),
                        "audio_postroll_error": post_roll_error,
                    }
        else:
            self._append_audio_buffer(source, raw_pcm)
        score_result.update(
            {
                "features": feature_payload,
                "score_method": feature_payload.get("score_method", "feature_baseline"),
                "consecutive_abnormal_seconds": consecutive_seconds,
                "required_consecutive_seconds": float(source.consecutive_seconds or 0.0),
                "maintenance_suppressed": maintenance_suppressed,
                "monitoring": self.get_monitoring_status(source_id),
            }
        )
        return score_result

    def score_autoencoder_file(
        self,
        source_id: str,
        file_path: str | Path,
        *,
        allow_alarm: bool = False,
    ) -> Dict[str, Any]:
        source = self._require_source(source_id)
        autoencoder_profile = dict((source.baseline_profile or {}).get("autoencoder") or {})
        if autoencoder_profile.get("status") != "ready" or not autoencoder_profile.get("model_path"):
            raise ValueError("audio autoencoder model is not ready")
        samples = self._samples_from_audio_files([file_path])
        windows = extract_log_mel_windows(samples, sample_rate=source.sample_rate)
        if windows.size == 0:
            raise ValueError("no audio samples captured")
        model = load_autoencoder_model(autoencoder_profile["model_path"], autoencoder_profile)
        scores = score_windows_with_autoencoder(windows, model)
        anomaly_score = float(np.max(scores)) if scores.size else 0.0
        feature_payload = {
            "score_method": "autoencoder_file",
            "model_kind": autoencoder_profile.get("model_kind", "numpy_linear_autoencoder"),
            "window_count": int(windows.shape[0]),
            "file_path": str(file_path),
            "warning_threshold": autoencoder_profile.get("warning_threshold", source.warning_threshold),
            "critical_threshold": autoencoder_profile.get("critical_threshold", source.critical_threshold),
        }
        result = self.record_score(
            source_id,
            score=anomaly_score,
            features=feature_payload,
            allow_alarm=allow_alarm,
        )
        result["score_method"] = "autoencoder_file"
        result["file_path"] = str(file_path)
        return result

    def start_monitoring(
        self,
        source_id: str,
        *,
        interval_seconds: int = 5,
        sample_seconds: int = 1,
        operating_condition: str = "",
        runner=None,
    ) -> Dict[str, Any]:
        source = self._require_source(source_id)
        self._validate_monitorable_source(source)
        interval = max(1, int(interval_seconds or 1))
        sample = max(1, int(sample_seconds or 1))
        condition = str(operating_condition or "").strip()
        with self._monitoring_lock:
            if source_id in self._baseline_capture_ids:
                raise ValueError("baseline_capture_already_running")
            if source_id in self._monitor_threads and self._monitor_threads[source_id].is_alive():
                if condition:
                    if condition != (self._monitor_states.get(source_id) or {}).get("operating_condition"):
                        self._reset_monitor_evidence(source_id)
                    self._monitor_states.setdefault(
                        source_id,
                        self._new_monitor_state(source_id),
                    )["operating_condition"] = condition
                return self.get_monitoring_status(source_id)
            stop_event = threading.Event()
            self._monitor_stop_events[source_id] = stop_event
            self._monitor_states[source_id] = {
                **self._new_monitor_state(source_id),
                "running": True,
                "interval_seconds": interval,
                "sample_seconds": sample,
                "operating_condition": condition,
                "started_at": datetime.now().isoformat(),
                "last_error": "",
            }
            thread = threading.Thread(
                target=self._monitor_loop,
                args=(source_id, stop_event, interval, sample, runner),
                daemon=True,
            )
            self._monitor_threads[source_id] = thread

        source.status = AudioSourceStatus.ONLINE
        source.last_error = ""
        source.updated_at = datetime.now()
        self.db.save_audio_source(source)
        thread.start()
        return self.get_monitoring_status(source_id)

    def start_ready_sources(
        self,
        *,
        interval_seconds: int = 5,
        sample_seconds: int = 1,
    ) -> Dict[str, Any]:
        """Restore monitoring for enabled sources with a validated baseline.

        Sources without a stream or a ready baseline are left stopped and
        reported to the operator. A single broken source must not prevent the
        remaining audio points from starting after a service restart.
        """
        started: List[str] = []
        skipped: List[Dict[str, str]] = []
        for source in self.get_all_audio_sources():
            if not source.is_enabled:
                skipped.append({"source_id": source.id, "reason": "disabled"})
                continue
            if source.baseline_status != "ready":
                skipped.append({"source_id": source.id, "reason": "baseline_not_ready"})
                continue
            try:
                self.start_monitoring(
                    source.id,
                    interval_seconds=interval_seconds,
                    sample_seconds=sample_seconds,
                )
                started.append(source.id)
            except Exception as exc:
                skipped.append({"source_id": source.id, "reason": str(exc)})
        return {"started": started, "skipped": skipped, "started_count": len(started)}

    def stop_monitoring(self, source_id: str) -> Dict[str, Any]:
        with self._monitoring_lock:
            stop_event = self._monitor_stop_events.pop(source_id, None)
            thread = self._monitor_threads.pop(source_id, None)
            state = self._monitor_states.setdefault(source_id, self._new_monitor_state(source_id))
            state["running"] = False
            state["stopped_at"] = datetime.now().isoformat()
            self._audio_buffers.pop(source_id, None)
            self._score_histories.pop(source_id, None)
            self._reset_monitor_evidence(source_id)
            self._monitor_evidence_contexts.pop(source_id, None)
        if stop_event:
            stop_event.set()
        if thread and thread.is_alive():
            thread.join(timeout=2)
        source = self.db.get_audio_source(source_id)
        if source and source.is_enabled:
            source.status = AudioSourceStatus.OFFLINE
            source.updated_at = datetime.now()
            self.db.save_audio_source(source)
        return self.get_monitoring_status(source_id)

    def get_monitoring_status(self, source_id: str) -> Dict[str, Any]:
        with self._monitoring_lock:
            state = dict(self._monitor_states.get(source_id) or self._new_monitor_state(source_id))
            thread = self._monitor_threads.get(source_id)
            state["running"] = bool(thread and thread.is_alive() and state.get("running"))
            completed = self._monitor_completed_at.get(source_id)
            age = max(0.0, time.monotonic() - completed) if completed is not None else None
            max_age = self._monitor_max_age(state)
            fresh = age is not None and age <= max_age and not state.get("last_error")
            available = fresh and state["running"] and state.get("last_score") is not None
            state.update(score_available=available, score_age_seconds=round(age, 3) if age is not None else None,
                         score_max_age_seconds=max_age,
                         result_status=("fresh" if available else "inactive" if not state["running"]
                                        else "unavailable" if state.get("last_error") else "stale" if age is not None else "pending"))
            if not available:
                state.update(last_score=None, last_severity="unavailable", consecutive_abnormal_seconds=0.0)
            return state

    def shutdown(self) -> None:
        for source_id in list(self._monitor_stop_events.keys()):
            self.stop_monitoring(source_id)

    def _require_source(self, source_id: str) -> AudioSource:
        source = self.db.get_audio_source(source_id)
        if not source:
            raise LookupError("audio source not found")
        return source

    @staticmethod
    def _new_monitor_state(source_id: str) -> Dict[str, Any]:
        return {
            "source_id": source_id,
            "running": False,
            "interval_seconds": None,
            "sample_seconds": None,
            "operating_condition": "",
            "started_at": None,
            "stopped_at": None,
            "last_checked_at": None,
            "last_severity": "unknown",
            "last_score": None,
            "consecutive_abnormal_seconds": 0.0,
            "continuity_scope": "sampled_audio_only",
            "continuity_note": "仅累计实际采集到的连续超限样本时长，不证明采样间隔内声音持续异常。",
            "last_error": "",
        }

    def _validate_monitorable_source(self, source: AudioSource) -> None:
        if not source.is_enabled:
            raise ValueError("audio source is disabled")
        if not self._resolve_stream_target(source)["resolved_stream_url"]:
            raise ValueError("audio stream url is required")
        if source.baseline_status != "ready":
            raise ValueError("audio baseline is not ready")
        baseline = source.baseline_profile or {}
        has_feature_profile = bool(baseline.get("features"))
        has_autoencoder = bool((baseline.get("autoencoder") or {}).get("model_path"))
        if not has_feature_profile and not has_autoencoder:
            raise ValueError("audio baseline profile is empty")

    def _smooth_monitor_score(self, source: AudioSource, instant_score: float) -> tuple[float, int]:
        if not math.isfinite(instant_score):
            raise ValueError("audio_score_not_finite")
        window_seconds = max(0.0, float(source.smoothing_seconds or 0.0))
        if window_seconds <= 0:
            return float(instant_score), 1
        now = time.monotonic()
        with self._monitoring_lock:
            history = self._score_histories.setdefault(source.id, [])
            history.append((now, float(instant_score)))
            self._score_histories[source.id] = [
                item for item in history if now - item[0] <= window_seconds
            ]
            scores = [item[1] for item in self._score_histories[source.id]]
        return float(np.median(np.asarray(scores, dtype=np.float64))), len(scores)

    def _mark_monitor_signal_unavailable(self, source: AudioSource, reason: str) -> None:
        self._reset_monitor_evidence(source.id, reason)
        source.status = AudioSourceStatus.ERROR
        source.current_score = None
        source.last_error = reason
        source.updated_at = datetime.now()
        self.db.save_audio_source(source)

    def _monitor_loop(
        self,
        source_id: str,
        stop_event: threading.Event,
        interval_seconds: int,
        sample_seconds: int,
        runner=None,
    ) -> None:
        while not stop_event.is_set():
            try:
                with self._monitoring_lock:
                    state = self._monitor_states.get(source_id) or {}
                    operating_condition = str(state.get("operating_condition") or "").strip()
                self.monitor_once(
                    source_id,
                    duration_seconds=sample_seconds,
                    window_seconds=1.0,
                    runner=runner,
                    timeout_seconds=sample_seconds + 8,
                    operating_condition=operating_condition,
                )
            except Exception as exc:
                source = self.db.get_audio_source(source_id)
                if source:
                    self._mark_monitor_failed(source, str(exc))
                with self._monitoring_lock:
                    state = self._monitor_states.setdefault(source_id, self._new_monitor_state(source_id))
                    state["last_error"] = self._excerpt(str(exc))
                    state["last_checked_at"] = datetime.now().isoformat()
            if stop_event.wait(max(1, int(interval_seconds or 1))):
                break
        with self._monitoring_lock:
            state = self._monitor_states.setdefault(source_id, self._new_monitor_state(source_id))
            state["running"] = False
            state["stopped_at"] = datetime.now().isoformat()

    def _build_capture_command(
        self,
        source: AudioSource,
        duration_seconds: int,
        *,
        loglevel: Optional[str] = "error",
        stream_url: Optional[str] = None,
    ) -> List[str]:
        stream_url = str(stream_url or self._resolve_stream_target(source)["resolved_stream_url"] or "").strip()
        command = [self.resolve_ffmpeg_command(self.system_config), "-hide_banner", "-nostdin"]
        if str(loglevel or "").strip():
            command.extend(["-loglevel", str(loglevel).strip()])
        if str(source.source_kind or "").lower() != "file":
            command.extend(["-rtsp_transport", "tcp"])
        command.extend(
            [
                "-i",
                stream_url,
                "-vn",
                "-ar",
                str(max(1, int(source.sample_rate or 16000))),
                "-ac",
                str(max(1, int(source.channel_count or 1))),
                "-f",
                "s16le",
                "-t",
                str(max(1, int(duration_seconds or 1))),
                "-",
            ]
        )
        return command

    @staticmethod
    def resolve_ffmpeg_command(system_config: Optional[SystemConfig] = None) -> str:
        runtime_config = system_config or SystemConfig()
        configured = str(getattr(runtime_config, "ffmpeg_path", "") or "").strip()
        env_override = str(os.environ.get("MONITOR_FFMPEG_PATH", "") or "").strip()

        candidates: List[str] = []
        if env_override:
            candidates.append(env_override)
        if configured:
            candidates.append(configured)
        candidates.extend(
            [
                "./bin/ffmpeg.exe",
                "./bin/ffmpeg",
                "./runtime/bin/ffmpeg.exe",
                "./runtime/bin/ffmpeg",
            ]
        )

        for raw_candidate in candidates:
            resolved = AudioSourceService._resolve_local_command_path(raw_candidate)
            if resolved:
                return resolved

        return "ffmpeg"

    @staticmethod
    def is_ffmpeg_available(system_config: Optional[SystemConfig] = None) -> bool:
        command = AudioSourceService.resolve_ffmpeg_command(system_config)
        if command.lower() == "ffmpeg":
            return shutil.which("ffmpeg") is not None
        return Path(command).exists()

    @staticmethod
    def _resolve_local_command_path(raw_path: str) -> str:
        candidate = str(raw_path or "").strip()
        if not candidate:
            return ""
        path = Path(candidate)
        if path.is_absolute():
            return str(path.resolve()) if path.exists() else ""
        resolved = Path.cwd() / path
        if resolved.exists():
            return str(resolved.resolve())
        return ""

    @staticmethod
    def _build_attempted_stream_result(candidate: Dict[str, str], result: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "source": candidate["source"],
            "stream_url": candidate["resolved_stream_url"],
            "linked_camera_id": candidate["linked_camera_id"],
            "linked_camera_name": candidate["linked_camera_name"],
            "status": result.get("status"),
            "diagnosis_code": result.get("diagnosis_code"),
            "diagnosis_summary": result.get("diagnosis_summary"),
            "audio_stream_present": bool(result.get("audio_stream_present")),
            "signal_detected": bool(result.get("signal_detected")),
            "returncode": result.get("returncode"),
        }

    @staticmethod
    def _stream_resolution_payload(candidate: Dict[str, str], candidates: List[Dict[str, str]]) -> Dict[str, Any]:
        return {
            "source": candidate["source"],
            "linked_camera_id": candidate["linked_camera_id"],
            "linked_camera_name": candidate["linked_camera_name"],
            "attempted_sources": [item["source"] for item in candidates],
        }

    def _diagnose_stream_probe(self, source: AudioSource, completed: subprocess.CompletedProcess) -> Dict[str, Any]:
        stderr_text = self._decode_process_output(completed.stderr)
        stdout_bytes = completed.stdout if isinstance(completed.stdout, bytes) else str(completed.stdout or "").encode(
            "latin1",
            errors="ignore",
        )
        metrics = self._summarize_probe_audio(stdout_bytes, sample_rate=source.sample_rate, channel_count=source.channel_count)
        audio_stream_present = "audio:" in stderr_text.lower()
        diagnosis_code = "probe_failed"
        diagnosis_summary = "音频流检测失败，请结合错误输出继续排查。"
        status = "error"

        lower_stderr = stderr_text.lower()
        if int(completed.returncode) == 0:
            if metrics["pcm_bytes"] <= 0:
                diagnosis_code = "audio_stream_no_samples"
                diagnosis_summary = "RTSP 可连通，但本次未采集到任何音频采样数据。"
            elif metrics["signal_detected"]:
                diagnosis_code = "audio_signal_detected"
                diagnosis_summary = "RTSP 可连通，系统已采集到有效音频样本。"
                status = "ok"
            else:
                diagnosis_code = "audio_stream_silent"
                diagnosis_summary = "RTSP 可连通且存在音轨，但采到的样本接近静音。"
                status = "silent"
        elif any(token in lower_stderr for token in ("unauthorized", "401", "authentication failed", "permission denied")):
            diagnosis_code = "auth_failed"
            diagnosis_summary = "音频流访问被拒绝，请优先检查 RTSP 账号、密码和权限。"
        elif any(token in lower_stderr for token in ("connection refused", "timed out", "no route to host", "failed to resolve", "network is unreachable")):
            diagnosis_code = "network_unreachable"
            diagnosis_summary = "音频流无法连通，请优先检查 RTSP 地址、网络连通性和设备在线状态。"
        elif any(token in lower_stderr for token in ("does not contain any stream", "matches no streams", "output file #0 does not contain any stream")):
            diagnosis_code = "no_audio_stream"
            diagnosis_summary = "当前 RTSP 可访问，但系统未在这一路码流中识别到音轨。"
        elif any(token in lower_stderr for token in ("invalid data found", "error while decoding", "decoder", "unsupported codec")):
            diagnosis_code = "audio_decode_failed"
            diagnosis_summary = "已连接到音频流，但当前环境未能正常解码该音频。"

        return {
            "status": status,
            "diagnosis_code": diagnosis_code,
            "diagnosis_summary": self._normalize_probe_summary_for_source(source, diagnosis_summary, diagnosis_code),
            "audio_stream_present": bool(audio_stream_present),
            "pcm_bytes": int(metrics["pcm_bytes"]),
            "sample_count": int(metrics["sample_count"]),
            "audio_level_rms": float(metrics["rms"]),
            "audio_level_peak": float(metrics["peak"]),
            "signal_detected": bool(metrics["signal_detected"]),
            "recommendations": self._build_stream_probe_recommendations(
                source,
                diagnosis_code,
                audio_stream_present=bool(audio_stream_present),
            ),
            "probe_duration_seconds": float(metrics["duration_seconds"]),
        }

    def _build_stream_probe_recommendations(
        self,
        source: AudioSource,
        diagnosis_code: str,
        *,
        audio_stream_present: bool,
    ) -> List[str]:
        if str(getattr(source, "source_kind", "") or "").strip().lower() == "file":
            return self._build_file_probe_recommendations(diagnosis_code, audio_stream_present=audio_stream_present)
        recommendations: List[str] = []
        stream_url = str(self._resolve_stream_target(source)["resolved_stream_url"] or "")
        is_hikvision = "streaming/channels/" in stream_url.lower()

        if diagnosis_code == "audio_signal_detected":
            recommendations.append("系统已经拿到有效音频，可继续执行 10~20 秒基线采集，再做短时监测验证。")
        elif diagnosis_code == "audio_stream_silent":
            recommendations.append("系统已连通 RTSP 且拿到音频采样，但音量接近静音；优先复核拾音器供电、IN/G 接线、海康音频输入源以及现场是否有实际发声。")
            recommendations.append("建议用海康网页端或 VLC/ffmpeg 录 5 秒同一路 RTSP；若独立工具录到的也是近乎静音，则问题更偏硬件或海康音频输入链路。")
        elif diagnosis_code == "no_audio_stream":
            recommendations.append("优先检查当前 RTSP 地址是否就是带音频的复合流，并确认海康后台已启用音频输入与音频编码。")
            recommendations.append("分别核对主码流和子码流是否都包含音频，不要只看网页预览有声音就默认当前 RTSP 一定带音轨。")
        elif diagnosis_code == "auth_failed":
            recommendations.append("优先检查 RTSP 账号密码、用户权限，以及是否被设备策略限制拉取该码流。")
        elif diagnosis_code == "network_unreachable":
            recommendations.append("先用 ping、telnet 554 或 VLC 独立验证 RTSP 是否可达，再回到系统内复测。")
        elif diagnosis_code == "audio_decode_failed":
            recommendations.append("请保留完整错误输出，优先核对海康音频编码类型，并确认当前 ffmpeg 环境支持该编码。")
        elif diagnosis_code in {"audio_stream_no_samples", "probe_timeout", "probe_failed"}:
            recommendations.append("建议先用海康网页端或 VLC 验证同一路 RTSP，再检查系统中的 sample_rate、channel_count 和 RTSP 地址填写是否一致。")

        if is_hikvision and diagnosis_code in {"audio_stream_silent", "no_audio_stream", "audio_stream_no_samples", "probe_failed"}:
            recommendations.append("海康设备建议同时截图“视频流设置”和“音频设置”，重点确认当前码流为复合流、音频输入为 line in、且与现场测试这一路 RTSP 完全一致。")
        attempted_sources = list((self._resolve_stream_target(source) or {}).get("attempted_sources") or [])
        if "linked_camera_main" in attempted_sources and "linked_camera_sub" in attempted_sources:
            recommendations.append("系统已按联动摄像头主码流、子码流顺序尝试拉流；若手机或网页有声而系统仍判定无音轨或近乎静音，请优先核对现场当前播放的是否就是本次被系统探测的那一路码流。")

        if not recommendations and audio_stream_present:
            recommendations.append("RTSP 已出现音轨信息，可继续做基线采集和短时监测，确认现场声音是否能稳定进入系统。")
        return recommendations

    @staticmethod
    def _build_file_probe_recommendations(diagnosis_code: str, *, audio_stream_present: bool) -> List[str]:
        if diagnosis_code == "audio_signal_detected":
            return ["系统已经拿到有效音频，可继续执行 10~20 秒基线采集，再做短时监测验证。"]
        if diagnosis_code == "audio_stream_silent":
            return [
                "系统已读取到音频文件，但样本接近静音；请优先检查文件内容是否就是现场可听到的目标声音。",
                "建议优先使用 16kHz、16-bit、单声道 WAV 样本，避免格式差异影响验证结果。",
            ]
        if diagnosis_code == "no_audio_stream":
            return [
                "当前文件可读取，但系统未识别到有效音轨；请优先检查文件是否包含有效音频内容。",
                "建议改用 WAV 样本复测，避免容器格式或转码问题影响判断。",
            ]
        if diagnosis_code == "audio_decode_failed":
            return ["请确认音频文件格式受当前 ffmpeg 支持，并优先使用 16kHz、16-bit WAV 样本。"]
        if diagnosis_code in {"audio_stream_no_samples", "probe_timeout", "probe_failed"}:
            return ["建议先在本机播放器中确认文件可正常播放，再检查样本路径、格式和读取权限是否正确。"]
        if audio_stream_present:
            return ["音频文件已出现音轨信息，可继续做基线采集和短时监测，确认样本是否稳定可用。"]
        return []

    @staticmethod
    def _normalize_probe_summary_for_source(source: AudioSource, summary: str, diagnosis_code: str) -> str:
        if str(getattr(source, "source_kind", "") or "").strip().lower() != "file":
            return summary

        summary_map = {
            "audio_signal_detected": "本地音频文件可读取，系统已采集到有效音频样本。",
            "audio_stream_no_samples": "本地音频文件可读取，但本次未采集到任何音频采样数据。",
            "audio_stream_silent": "本地音频文件可读取且存在音轨，但采到的样本接近静音。",
            "auth_failed": "本地音频文件访问被拒绝，请优先检查文件路径和读取权限。",
            "network_unreachable": "本地音频文件无法访问，请优先检查文件路径是否存在以及当前进程是否有读取权限。",
            "no_audio_stream": "当前本地音频文件可读取，但系统未识别到有效音轨。",
            "audio_decode_failed": "本地音频文件已读取，但当前环境未能正常解码该音频。",
            "probe_failed": "本地音频文件检测失败，请结合错误输出继续排查。",
        }
        return summary_map.get(diagnosis_code, summary.replace("RTSP", "本地音频文件"))

    @staticmethod
    def _decode_process_output(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return str(value)

    def _summarize_probe_audio(
        self,
        raw_pcm: Any,
        *,
        sample_rate: int,
        channel_count: int,
    ) -> Dict[str, Any]:
        if isinstance(raw_pcm, str):
            raw_pcm = raw_pcm.encode("latin1", errors="ignore")
        raw_pcm = raw_pcm or b""
        samples = self._samples_from_pcm(raw_pcm, channel_count=channel_count)
        if samples.size == 0:
            return {
                "pcm_bytes": len(raw_pcm),
                "sample_count": 0,
                "duration_seconds": 0.0,
                "rms": 0.0,
                "peak": 0.0,
                "signal_detected": False,
            }

        rms = float(np.sqrt(np.mean(np.square(samples))))
        peak = float(np.max(np.abs(samples)))
        duration_seconds = float(samples.size / max(1, int(sample_rate or 16000)))
        signal_detected = rms >= 0.002 or peak >= 0.01
        return {
            "pcm_bytes": len(raw_pcm),
            "sample_count": int(samples.size),
            "duration_seconds": duration_seconds,
            "rms": rms,
            "peak": peak,
            "signal_detected": bool(signal_detected),
        }

    @staticmethod
    def _format_probe_stdout_excerpt(value: Any) -> str:
        if not value:
            return ""
        if isinstance(value, bytes):
            return f"<captured_pcm_bytes={len(value)}>"
        return str(value)

    def _persist_probe_result(self, source: AudioSource, result: Dict[str, Any]) -> None:
        if not source.is_enabled:
            source.status = AudioSourceStatus.DISABLED
            source.last_error = ""
        else:
            status = str(result.get("status") or "").strip().lower()
            diagnosis_summary = str(result.get("diagnosis_summary") or "").strip()
            stderr_excerpt = self._excerpt(result.get("stderr_excerpt"))

            if status == "ok":
                source.status = AudioSourceStatus.ONLINE
                source.last_error = ""
            elif status in {"silent", "error", "timeout"}:
                source.status = AudioSourceStatus.ERROR
                source.last_error = self._excerpt(diagnosis_summary or stderr_excerpt)
            else:
                return

        source.updated_at = datetime.now()
        self.db.save_audio_source(source)

    def _mark_capture_failed(self, source: AudioSource, message: str) -> None:
        self._reset_monitor_evidence(source.id, self._excerpt(message))
        source.current_score = None
        source.status = AudioSourceStatus.ERROR
        source.baseline_status = "failed"
        source.last_error = self._excerpt(message)
        source.updated_at = datetime.now()
        self.db.save_audio_source(source)

    def _mark_monitor_failed(self, source: AudioSource, message: str) -> None:
        self._reset_monitor_evidence(source.id, self._excerpt(message))
        source.status = AudioSourceStatus.ERROR if source.is_enabled else AudioSourceStatus.DISABLED
        source.current_score = None
        source.last_error = self._excerpt(message)
        source.updated_at = datetime.now()
        self.db.save_audio_source(source)

    def _capture_feature_rows_from_stream(
        self,
        source: AudioSource,
        *,
        duration_seconds: int,
        window_seconds: float,
        runner=None,
        timeout_seconds: Optional[int] = None,
    ) -> List[Dict[str, float]]:
        raw_pcm = self._capture_pcm_from_stream(
            source,
            duration_seconds=duration_seconds,
            runner=runner,
            timeout_seconds=timeout_seconds,
        )
        return self._extract_feature_rows_from_pcm(
            raw_pcm,
            sample_rate=source.sample_rate,
            channel_count=source.channel_count,
            window_seconds=window_seconds,
        )

    def _capture_pcm_from_stream(
        self,
        source: AudioSource,
        *,
        duration_seconds: int,
        runner=None,
        timeout_seconds: Optional[int] = None,
    ) -> bytes:
        duration = max(1, int(duration_seconds or 1))
        timeout = max(1, int(timeout_seconds or (duration + 8)))
        if not self._resolve_stream_target(source)["resolved_stream_url"]:
            raise ValueError("audio stream url is required")
        command = self._build_capture_command(source, duration)
        run = runner or subprocess.run
        try:
            completed = run(
                command,
                capture_output=True,
                text=False,
                timeout=timeout,
                check=False,
            )
        except FileNotFoundError as exc:
            raise RuntimeError("ffmpeg_not_found") from exc
        except subprocess.TimeoutExpired as exc:
            message = self._excerpt(exc.stderr) or "ffmpeg capture timeout"
            raise RuntimeError(message) from exc
        if int(completed.returncode) != 0:
            message = self._excerpt(completed.stderr) or self._excerpt(completed.stdout) or "ffmpeg capture failed"
            raise RuntimeError(message)
        return completed.stdout or b""

    def _resolve_stream_target(self, source: AudioSource) -> Dict[str, str]:
        candidates = self._resolve_stream_candidates(source)
        if candidates:
            selected = candidates[0]
            return {
                **selected,
                "attempted_sources": [item["source"] for item in candidates],
            }

        configured_stream_url = str(getattr(source, "stream_url", "") or "").strip()
        linked_camera_id = str(getattr(source, "linked_camera_id", "") or "").strip()
        return {
            "configured_stream_url": configured_stream_url,
            "resolved_stream_url": "",
            "source": "missing",
            "linked_camera_id": linked_camera_id,
            "linked_camera_name": "",
            "attempted_sources": [],
        }

    def _resolve_stream_candidates(self, source: AudioSource) -> List[Dict[str, str]]:
        configured_stream_url = str(getattr(source, "stream_url", "") or "").strip()
        linked_camera_id = str(getattr(source, "linked_camera_id", "") or "").strip()
        if configured_stream_url:
            return [
                {
                    "configured_stream_url": configured_stream_url,
                    "resolved_stream_url": configured_stream_url,
                    "source": "audio_source",
                    "linked_camera_id": linked_camera_id,
                    "linked_camera_name": "",
                }
            ]

        if not linked_camera_id:
            return []

        camera = self.db.get_camera(linked_camera_id)
        if not camera:
            return []

        linked_camera_name = str(getattr(camera, "name", "") or "").strip()
        candidates: List[Dict[str, str]] = []
        for source_name, linked_stream_url in (
            ("linked_camera_main", str(getattr(camera, "rtsp_main", "") or "").strip()),
            ("linked_camera_sub", str(getattr(camera, "rtsp_sub", "") or "").strip()),
            ("linked_camera_rtsp_url", str(getattr(camera, "rtsp_url", "") or "").strip()),
        ):
            if not linked_stream_url:
                continue
            if any(item["resolved_stream_url"] == linked_stream_url for item in candidates):
                continue
            candidates.append(
                {
                    "configured_stream_url": configured_stream_url,
                    "resolved_stream_url": linked_stream_url,
                    "source": source_name,
                    "linked_camera_id": linked_camera_id,
                    "linked_camera_name": linked_camera_name,
                }
            )
        return candidates

    def _score_autoencoder_monitor_window(
        self,
        source: AudioSource,
        profile: Dict[str, Any],
        *,
        raw_pcm: bytes,
    ) -> tuple[float, Dict[str, Any], str]:
        samples = self._samples_from_pcm(raw_pcm, channel_count=source.channel_count)
        windows = extract_log_mel_windows(samples, sample_rate=source.sample_rate)
        if windows.size == 0:
            raise ValueError("no audio samples captured")
        model = load_autoencoder_model(profile["model_path"], profile)
        scores = score_windows_with_autoencoder(windows, model)
        warning = profile.get("warning_threshold", source.warning_threshold)
        critical = profile.get("critical_threshold", source.critical_threshold)
        anomaly_score = float(np.percentile(scores, 90)) if scores.size else 0.0
        abnormal_ratio = (
            float(np.mean(scores >= float(warning)))
            if scores.size and warning is not None
            else 0.0
        )
        severity = classify_audio_score(anomaly_score, warning, critical)
        return (
            anomaly_score,
            {
                "score_method": "autoencoder",
                "model_kind": profile.get("model_kind", "numpy_linear_autoencoder"),
                "window_count": int(windows.shape[0]),
                "warning_threshold": warning,
                "critical_threshold": critical,
                "window_scores": [round(float(value), 4) for value in scores.tolist()],
                "abnormal_window_ratio": abnormal_ratio,
                "required_abnormal_window_ratio": max(
                    0.0,
                    min(1.0, float(profile.get("abnormal_window_ratio_threshold", 0.5) or 0.5)),
                ),
            },
            severity,
        )

    def _append_audio_buffer(self, source: AudioSource, raw_pcm: bytes) -> None:
        if not raw_pcm:
            return
        max_bytes = self._audio_duration_to_bytes(source, self.AUDIO_BUFFER_SECONDS)
        with self._monitoring_lock:
            current = dict(self._audio_buffers.get(source.id) or {})
            combined = bytes(current.get("pcm") or b"") + bytes(raw_pcm)
            self._audio_buffers[source.id] = {
                "pcm": self._trim_pcm_bytes(combined, max_bytes, channel_count=source.channel_count),
                "sample_rate": max(1, int(source.sample_rate or 16000)),
                "channel_count": max(1, int(source.channel_count or 1)),
                "sample_width": self.AUDIO_SAMPLE_WIDTH_BYTES,
                "updated_at": datetime.now().isoformat(),
            }

    def _attach_alarm_audio_clip(
        self,
        source: AudioSource,
        alarm,
        *,
        pre_roll_pcm: Optional[bytes] = None,
        current_pcm: Optional[bytes] = None,
        post_roll_pcm: Optional[bytes] = None,
    ) -> bool:
        clip_pcm = self._build_alarm_clip_pcm(
            source,
            pre_roll_pcm=pre_roll_pcm,
            current_pcm=current_pcm,
            post_roll_pcm=post_roll_pcm,
        )
        if not clip_pcm:
            return False

        clip_root = self._get_alarm_audio_root()
        clip_dir = clip_root / (alarm.occurred_at.strftime("%Y%m%d") if isinstance(alarm.occurred_at, datetime) else datetime.now().strftime("%Y%m%d"))
        clip_dir.mkdir(parents=True, exist_ok=True)
        clip_path = clip_dir / f"{alarm.id}.wav"
        with wave.open(str(clip_path), "wb") as wav_file:
            wav_file.setnchannels(max(1, int(source.channel_count or 1)))
            wav_file.setsampwidth(self.AUDIO_SAMPLE_WIDTH_BYTES)
            wav_file.setframerate(max(1, int(source.sample_rate or 16000)))
            wav_file.writeframes(clip_pcm)

        alarm.data["audio_clip_path"] = str(clip_path.resolve())
        alarm.data["audio_clip_format"] = "wav"
        alarm.data["audio_sample_rate"] = max(1, int(source.sample_rate or 16000))
        alarm.data["audio_channel_count"] = max(1, int(source.channel_count or 1))
        alarm.data["audio_sample_width_bytes"] = self.AUDIO_SAMPLE_WIDTH_BYTES
        alarm.data["audio_clip_seconds"] = round(
            len(clip_pcm) / max(1, self._audio_bytes_per_second(source)),
            3,
        )
        alarm.data["audio_clip_status"] = "captured"
        alarm.data["audio_capture_mode"] = "monitor_buffer_postroll" if post_roll_pcm else "monitor_buffer"
        alarm.data["audio_clip_created_at"] = datetime.now().isoformat()
        if post_roll_pcm:
            alarm.data["audio_postroll_seconds"] = round(self._pcm_duration_seconds(source, post_roll_pcm), 3)
        self.cleanup_alarm_audio_clips()
        return True

    def _save_alarm_audio_clip(
        self,
        source: AudioSource,
        alarm_id: str,
        *,
        pre_roll_pcm: Optional[bytes] = None,
        current_pcm: Optional[bytes] = None,
        post_roll_pcm: Optional[bytes] = None,
        post_roll_error: str = "",
    ) -> bool:
        alarm = None
        for _ in range(5):
            alarm = self.db.get_alarm(alarm_id)
            if alarm:
                break
            threading.Event().wait(0.2)
        if not alarm:
            return False
        clip_saved = self._attach_alarm_audio_clip(
            source,
            alarm,
            pre_roll_pcm=pre_roll_pcm,
            current_pcm=current_pcm,
            post_roll_pcm=post_roll_pcm,
        )
        if clip_saved:
            if post_roll_error:
                alarm.data["audio_postroll_error"] = post_roll_error
            self.db.save_alarm(alarm)
        else:
            alarm.data["audio_clip_status"] = "unavailable"
            if post_roll_error:
                alarm.data["audio_postroll_error"] = post_roll_error
            self.db.save_alarm(alarm)
        return clip_saved

    def _build_alarm_clip_pcm(
        self,
        source: AudioSource,
        *,
        pre_roll_pcm: Optional[bytes] = None,
        current_pcm: Optional[bytes] = None,
        post_roll_pcm: Optional[bytes] = None,
    ) -> bytes:
        parts = [
            bytes(pre_roll_pcm or b""),
            bytes(current_pcm or b""),
            bytes(post_roll_pcm or b""),
        ]
        clip_pcm = b"".join(part for part in parts if part)
        max_seconds = (
            self._audio_preroll_seconds()
            + self._pcm_duration_seconds(source, current_pcm)
            + self._pcm_duration_seconds(source, post_roll_pcm)
        )
        return self._trim_pcm_bytes(
            clip_pcm,
            self._audio_duration_to_bytes(source, max_seconds),
            channel_count=source.channel_count,
        )

    def _get_buffer_tail(self, source_id: str, max_bytes: int) -> bytes:
        with self._monitoring_lock:
            state = dict(self._audio_buffers.get(source_id) or {})
        return self._trim_pcm_bytes(
            bytes(state.get("pcm") or b""),
            max_bytes,
            channel_count=int(state.get("channel_count") or 1),
        )

    def _get_alarm_audio_root(self) -> Path:
        configured = str(getattr(self.system_config, "alarm_audio_dir", "./data/alarm_audio") or "./data/alarm_audio").strip()
        return Path(configured).resolve()

    def cleanup_alarm_audio_clips(self) -> Dict[str, Any]:
        root = self._get_alarm_audio_root()
        root.mkdir(parents=True, exist_ok=True)

        retention_days = self._audio_retention_days()
        max_storage_bytes = self._audio_max_storage_bytes()
        now = datetime.now()
        removed_count = 0
        removed_bytes = 0
        kept_files: List[Dict[str, Any]] = []

        for path in sorted(root.rglob("*.wav")):
            try:
                stat = path.stat()
            except OSError:
                continue
            file_info = {
                "path": path,
                "size": int(stat.st_size),
                "modified_at": datetime.fromtimestamp(stat.st_mtime),
            }
            if retention_days > 0 and file_info["modified_at"] < now - timedelta(days=retention_days):
                removed = self._delete_alarm_audio_file(path)
                removed_count += int(removed.get("removed", 0))
                removed_bytes += int(removed.get("bytes", 0))
                continue
            kept_files.append(file_info)

        total_bytes = sum(int(item["size"]) for item in kept_files)
        if max_storage_bytes > 0 and total_bytes > max_storage_bytes:
            for file_info in sorted(kept_files, key=lambda item: item["modified_at"]):
                if total_bytes <= max_storage_bytes:
                    break
                removed = self._delete_alarm_audio_file(file_info["path"])
                if not removed.get("removed"):
                    continue
                removed_count += 1
                removed_bytes += int(file_info["size"])
                total_bytes -= int(file_info["size"])

        self._cleanup_empty_alarm_audio_dirs(root)
        return {
            "root": str(root),
            "removed_count": removed_count,
            "removed_bytes": removed_bytes,
            "retention_days": retention_days,
            "max_storage_bytes": max_storage_bytes,
        }

    def _delete_alarm_audio_file(self, path: Path) -> Dict[str, Any]:
        try:
            size = int(path.stat().st_size)
        except OSError:
            size = 0
        try:
            path.unlink(missing_ok=True)
        except OSError:
            return {"removed": 0, "bytes": 0}
        return {"removed": 1, "bytes": size}

    @staticmethod
    def _cleanup_empty_alarm_audio_dirs(root: Path) -> None:
        for directory in sorted((path for path in root.rglob("*") if path.is_dir()), reverse=True):
            try:
                next(directory.iterdir())
            except StopIteration:
                try:
                    directory.rmdir()
                except OSError:
                    continue
            except OSError:
                continue

    def _audio_preroll_seconds(self) -> int:
        return max(0, int(getattr(self.system_config, "alarm_audio_preroll_seconds", self.ALARM_AUDIO_PREROLL_SECONDS) or self.ALARM_AUDIO_PREROLL_SECONDS))

    def _audio_postroll_seconds(self) -> int:
        return max(0, int(getattr(self.system_config, "alarm_audio_postroll_seconds", 15) or 15))

    def _audio_retention_days(self) -> int:
        return max(0, int(getattr(self.system_config, "alarm_audio_retention_days", 15) or 15))

    def _audio_max_storage_bytes(self) -> int:
        max_storage_mb = max(0, int(getattr(self.system_config, "alarm_audio_max_storage_mb", 2048) or 2048))
        return max_storage_mb * 1024 * 1024

    def _audio_duration_to_bytes(self, source: AudioSource, seconds: float) -> int:
        return int(max(0.0, float(seconds or 0.0)) * self._audio_bytes_per_second(source))

    def _audio_bytes_per_second(self, source: AudioSource) -> int:
        return (
            max(1, int(source.sample_rate or 16000))
            * max(1, int(source.channel_count or 1))
            * self.AUDIO_SAMPLE_WIDTH_BYTES
        )

    def _pcm_duration_seconds(self, source: AudioSource, raw_pcm: Optional[bytes]) -> float:
        if not raw_pcm:
            return 0.0
        bytes_per_second = self._audio_bytes_per_second(source)
        if bytes_per_second <= 0:
            return 0.0
        return len(raw_pcm) / float(bytes_per_second)

    @classmethod
    def _trim_pcm_bytes(cls, raw_pcm: bytes, max_bytes: int, *, channel_count: int) -> bytes:
        if not raw_pcm or max_bytes <= 0:
            return b""
        frame_size = max(1, int(channel_count or 1)) * cls.AUDIO_SAMPLE_WIDTH_BYTES
        bounded = bytes(raw_pcm[-max_bytes:])
        usable = len(bounded) - (len(bounded) % frame_size)
        if usable <= 0:
            return b""
        return bounded[-usable:]

    @staticmethod
    def _extract_feature_rows_from_pcm(
        raw_pcm: Any,
        *,
        sample_rate: int,
        channel_count: int,
        window_seconds: float,
    ) -> List[Dict[str, float]]:
        if not raw_pcm:
            return []
        if isinstance(raw_pcm, str):
            raw_pcm = raw_pcm.encode("latin1", errors="ignore")
        sample_rate = max(1, int(sample_rate or 16000))
        channel_count = max(1, int(channel_count or 1))
        values = np.frombuffer(raw_pcm, dtype="<i2")
        if values.size == 0:
            return []
        if channel_count > 1:
            usable = values.size - (values.size % channel_count)
            if usable <= 0:
                return []
            values = values[:usable].reshape(-1, channel_count).mean(axis=1)
        samples = values.astype(np.float32) / 32768.0
        window_size = max(1, int(sample_rate * max(0.1, float(window_seconds or 1.0))))
        rows: List[Dict[str, float]] = []
        for start in range(0, samples.size - window_size + 1, window_size):
            window = samples[start : start + window_size]
            rows.append(extract_audio_features(window, sample_rate=sample_rate))
        return rows

    @staticmethod
    def _samples_from_pcm(raw_pcm: Any, *, channel_count: int = 1) -> np.ndarray:
        if not raw_pcm:
            return np.asarray([], dtype=np.float32)
        if isinstance(raw_pcm, str):
            raw_pcm = raw_pcm.encode("latin1", errors="ignore")
        channel_count = max(1, int(channel_count or 1))
        values = np.frombuffer(raw_pcm, dtype="<i2")
        if values.size == 0:
            return np.asarray([], dtype=np.float32)
        if channel_count > 1:
            usable = values.size - (values.size % channel_count)
            if usable <= 0:
                return np.asarray([], dtype=np.float32)
            values = values[:usable].reshape(-1, channel_count).mean(axis=1)
        return values.astype(np.float32) / 32768.0

    @classmethod
    def _samples_from_audio_files(cls, files: List[str | Path]) -> np.ndarray:
        paths = [Path(path) for path in list(files or [])]
        if not paths:
            raise ValueError("audio sample files are required")
        chunks = [cls._samples_from_wav_file(path) for path in paths]
        samples = [chunk for chunk in chunks if chunk.size]
        if not samples:
            raise ValueError("no audio samples captured")
        return np.concatenate(samples).astype(np.float32)

    @staticmethod
    def _samples_from_wav_file(path: Path) -> np.ndarray:
        if not path.exists():
            raise ValueError(f"audio sample file not found: {path}")
        if path.suffix.lower() != ".wav":
            raise ValueError("only wav sample files are supported for offline audio validation")
        with wave.open(str(path), "rb") as wav:
            sample_width = wav.getsampwidth()
            channel_count = max(1, int(wav.getnchannels() or 1))
            raw = wav.readframes(wav.getnframes())
        if sample_width != 2:
            raise ValueError("offline wav samples must be 16-bit PCM")
        return AudioSourceService._samples_from_pcm(raw, channel_count=channel_count)

    @staticmethod
    def _excerpt(value: Any, limit: int = 1000) -> str:
        if value is None:
            return ""
        if isinstance(value, bytes):
            value = value.decode("utf-8", errors="replace")
        return str(value).strip()[:limit]
