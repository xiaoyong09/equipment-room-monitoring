"""
语音服务
"""

import logging
import os
import queue
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path

logger = logging.getLogger(__name__)

try:
    import pyttsx3
    PYTTSX3_AVAILABLE = True
except ImportError:
    PYTTSX3_AVAILABLE = False


class VoiceService:
    """本机 TTS 语音播报服务。"""

    PRESET_MESSAGES = {
        "fire": "注意，检测到火情，请立即检查。",
        "smoke": "注意，检测到烟雾，请立即检查。",
        "water_leak": "注意，检测到漏水，请立即检查。",
        "intrusion": "警告，检测到非法入侵，请立即核查。",
        "temp_high": "温度过高告警，请检查设备。",
        "sensor_alarm": "传感器告警，请及时处理。",
        "welcome": "欢迎使用设备机房智能监控系统。",
        "test": "语音测试正常。",
    }

    def __init__(self, enabled: bool = True, volume: float = 0.8):
        self.enabled = bool(enabled)
        self.volume = max(0.0, min(1.0, volume))
        self._queue: queue.Queue = queue.Queue()
        self._playing = False
        self._player_thread = None
        self._tts_engine = None
        self._last_requested_at = ""
        self._last_completed_at = ""
        self._last_error = ""

    def configure(self, enabled=None, volume=None):
        if volume is not None:
            self.set_volume(volume)

        if enabled is None:
            return

        next_enabled = bool(enabled)
        if next_enabled == self.enabled:
            return

        self.enabled = next_enabled
        if self.enabled:
            self._last_error = ""
            self.start()
            return

        self._clear_queue()
        self.stop()

    def _init_tts(self) -> bool:
        """在播放线程内初始化 TTS 引擎，避免跨线程 COM 状态异常。"""
        if not PYTTSX3_AVAILABLE:
            self._last_error = "pyttsx3 is not installed"
            return False

        try:
            self._prepare_windows_tts_runtime()
            self._tts_engine = pyttsx3.init()
            self._tts_engine.setProperty("volume", self.volume)
            voices = self._tts_engine.getProperty("voices")
            for voice in voices:
                name = str(getattr(voice, "name", "") or "").lower()
                voice_id = str(getattr(voice, "id", "") or "").lower()
                if "chinese" in name or "zh" in voice_id:
                    self._tts_engine.setProperty("voice", voice.id)
                    break
            self._last_error = ""
            return True
        except Exception as exc:
            logger.exception("TTS init error: %s", exc)
            self._tts_engine = None
            self._last_error = str(exc)
            return False

    @staticmethod
    def _prepare_windows_tts_runtime() -> None:
        """Make bundled pywin32 discoverable when the release has no .pth files."""
        if os.name != "nt":
            return
        executable_root = Path(sys.executable).resolve().parent
        site_packages = executable_root / "Lib" / "site-packages"
        candidates = [
            site_packages,
            site_packages / "win32",
            site_packages / "win32" / "lib",
            site_packages / "win32com",
            site_packages / "win32com" / "lib",
            site_packages / "pywin32_system32",
            executable_root / "pywin32_system32",
        ]
        for candidate in candidates:
            candidate_text = str(candidate)
            if candidate.exists() and candidate_text not in sys.path:
                sys.path.insert(0, candidate_text)
            if candidate.exists() and hasattr(os, "add_dll_directory"):
                try:
                    os.add_dll_directory(candidate_text)
                except (FileNotFoundError, OSError):
                    pass

    def _shutdown_tts(self):
        if self._tts_engine is None:
            return
        try:
            self._tts_engine.stop()
        except Exception:
            logger.exception("TTS shutdown error")
        finally:
            self._tts_engine = None

    def _clear_queue(self):
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def start(self):
        """启动语音服务工作线程。"""
        if not self.enabled:
            return
        if self._player_thread and self._player_thread.is_alive():
            return
        self._playing = True
        self._player_thread = threading.Thread(target=self._play_loop, daemon=True, name="voice-service")
        self._player_thread.start()

    def stop(self):
        """停止语音服务。"""
        self._playing = False
        if self._player_thread:
            self._queue.put(None)
            self._player_thread.join(timeout=2)
            self._player_thread = None
        self._shutdown_tts()

    def _play_loop(self):
        while self._playing:
            try:
                task = self._queue.get(timeout=1)
            except queue.Empty:
                continue

            if task is None:
                continue
            self._execute_task(task)

        self._shutdown_tts()

    def _execute_task(self, task: dict):
        text = task.get("text", "")
        preset_key = task.get("preset", "")
        completion_event = task.get("completion_event")
        completion_result = task.get("completion_result")

        if preset_key and preset_key in self.PRESET_MESSAGES:
            text = self.PRESET_MESSAGES[preset_key]

        if not text:
            self._finish_task(completion_event, completion_result, ok=False, error="Empty TTS text")
            return

        if not self._tts_engine and not self._init_tts():
            self._finish_task(
                completion_event,
                completion_result,
                ok=False,
                error=self._last_error or "TTS engine unavailable",
            )
            return

        try:
            self._tts_engine.setProperty("volume", self.volume)
            self._tts_engine.say(text)
            self._tts_engine.runAndWait()
            self._last_completed_at = datetime.now(UTC).isoformat()
            self._last_error = ""
            self._finish_task(completion_event, completion_result, ok=True)
        except Exception as exc:
            logger.exception("TTS play error: %s", exc)
            self._last_error = str(exc)
            self._shutdown_tts()
            self._finish_task(completion_event, completion_result, ok=False, error=self._last_error)

    @staticmethod
    def _finish_task(completion_event, completion_result, ok: bool, error: str = ""):
        if completion_result is not None:
            completion_result["ok"] = ok
            completion_result["error"] = error
        if completion_event is not None:
            completion_event.set()

    def _enqueue(self, payload: dict, wait: bool = False, timeout_seconds: float = 5.0):
        if not self.enabled:
            self._last_error = "TTS is disabled"
            if wait:
                raise RuntimeError(self._last_error)
            return False

        self.start()

        completion_event = None
        completion_result = None
        if wait:
            completion_event = threading.Event()
            completion_result = {"ok": False, "error": ""}
            payload = {
                **payload,
                "completion_event": completion_event,
                "completion_result": completion_result,
            }

        self._queue.put(payload)

        if not wait:
            return True

        if not completion_event.wait(timeout=max(0.1, float(timeout_seconds))):
            self._last_error = "TTS playback timed out"
            raise RuntimeError(self._last_error)

        if not completion_result["ok"]:
            raise RuntimeError(completion_result["error"] or self._last_error or "TTS engine unavailable")
        return True

    def speak(self, text: str):
        if self.enabled:
            self._last_requested_at = datetime.now(UTC).isoformat()
            self._enqueue({"text": text, "preset": None})

    def speak_preset(self, preset_key: str):
        if self.enabled and preset_key in self.PRESET_MESSAGES:
            self._last_requested_at = datetime.now(UTC).isoformat()
            self._enqueue({"text": "", "preset": preset_key})

    def speak_alarm(self, alarm_type: str):
        type_key = str(alarm_type or "").lower()
        if type_key in {"fire", "smoke", "water_leak", "intrusion", "temp_high"}:
            self.speak_preset(type_key)
        else:
            self.speak_preset("sensor_alarm")

    def set_volume(self, volume: float):
        self.volume = max(0.0, min(1.0, volume))

    def test(self, timeout_seconds: float = 5.0):
        self._last_requested_at = datetime.now(UTC).isoformat()
        return self._enqueue(
            {"text": self.PRESET_MESSAGES["test"], "preset": None},
            wait=True,
            timeout_seconds=timeout_seconds,
        )

    def get_status(self) -> dict:
        return {
            "enabled": bool(self.enabled),
            "engine_available": self._tts_engine is not None,
            "queue_size": self._queue.qsize(),
            "playing": bool(self._playing and self._player_thread and self._player_thread.is_alive()),
            "volume": self.volume,
            "last_requested_at": self._last_requested_at,
            "last_completed_at": self._last_completed_at,
            "last_error": self._last_error,
            "pyttsx3_available": PYTTSX3_AVAILABLE,
        }
