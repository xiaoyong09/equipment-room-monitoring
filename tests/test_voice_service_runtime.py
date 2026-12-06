import threading
import sys
from types import SimpleNamespace

import pytest

import backend.services.voice_service as voice_service_module
from backend.services.voice_service import VoiceService


class FakeEngine:
    def __init__(self):
        self.properties = {}
        self.spoken = []
        self.stopped = 0

    def setProperty(self, key, value):
        self.properties[key] = value

    def getProperty(self, key):
        if key == "voices":
            return []
        return self.properties.get(key)

    def say(self, text):
        self.spoken.append(text)

    def runAndWait(self):
        return None

    def stop(self):
        self.stopped += 1


def test_voice_service_restarts_worker_when_enabled_again(monkeypatch):
    engines = []

    def fake_init():
        engine = FakeEngine()
        engines.append(engine)
        return engine

    monkeypatch.setattr(voice_service_module, "PYTTSX3_AVAILABLE", True)
    monkeypatch.setattr(voice_service_module, "pyttsx3", SimpleNamespace(init=fake_init), raising=False)

    service = VoiceService(enabled=False, volume=0.7)

    service.configure(enabled=True)
    service.test(timeout_seconds=1)
    first_thread = service._player_thread

    assert first_thread is not None
    assert first_thread.is_alive()
    assert engines[0].spoken == [service.PRESET_MESSAGES["test"]]

    service.configure(enabled=False)
    assert service._player_thread is None

    service.configure(enabled=True)
    service.test(timeout_seconds=1)

    assert service._player_thread is not None
    assert service._player_thread is not first_thread
    assert service._player_thread.is_alive()
    assert engines[-1].spoken == [service.PRESET_MESSAGES["test"]]

    service.stop()


def test_voice_service_test_raises_when_tts_init_fails(monkeypatch):
    monkeypatch.setattr(voice_service_module, "PYTTSX3_AVAILABLE", True)
    monkeypatch.setattr(
        voice_service_module,
        "pyttsx3",
        SimpleNamespace(init=lambda: (_ for _ in ()).throw(RuntimeError("engine bootstrap failed"))),
        raising=False,
    )

    service = VoiceService(enabled=True)

    with pytest.raises(RuntimeError, match="engine bootstrap failed"):
        service.test(timeout_seconds=1)

    service.stop()


def test_voice_service_test_raises_when_disabled():
    service = VoiceService(enabled=False)

    with pytest.raises(RuntimeError, match="TTS is disabled"):
        service.test(timeout_seconds=1)


def test_voice_service_wait_times_out_when_worker_hangs(monkeypatch):
    monkeypatch.setattr(voice_service_module, "PYTTSX3_AVAILABLE", True)
    monkeypatch.setattr(voice_service_module, "pyttsx3", SimpleNamespace(init=FakeEngine), raising=False)

    service = VoiceService(enabled=True)

    original_execute = service._execute_task

    def blocked_execute(task):
        completion_event = task.get("completion_event")
        if completion_event is None:
            return original_execute(task)
        threading.Event().wait(0.2)

    monkeypatch.setattr(service, "_execute_task", blocked_execute)

    with pytest.raises(RuntimeError, match="TTS playback timed out"):
        service.test(timeout_seconds=0.1)

    service.stop()


def test_windows_tts_runtime_registers_pywin32_module_paths(tmp_path, monkeypatch):
    runtime_root = tmp_path / "python-runtime"
    site_packages = runtime_root / "Lib" / "site-packages"
    expected = [
        site_packages,
        site_packages / "win32",
        site_packages / "win32" / "lib",
        site_packages / "win32com",
        site_packages / "win32com" / "lib",
        site_packages / "pywin32_system32",
        runtime_root / "pywin32_system32",
    ]
    for path in expected:
        path.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(voice_service_module.os, "name", "nt")
    monkeypatch.setattr(voice_service_module.sys, "executable", str(runtime_root / "python.exe"))
    monkeypatch.setattr(voice_service_module.os, "add_dll_directory", lambda _path: None, raising=False)
    original_path = list(sys.path)
    try:
        VoiceService._prepare_windows_tts_runtime()
        for path in expected:
            assert str(path) in sys.path
    finally:
        sys.path[:] = original_path
