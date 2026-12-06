import importlib.util
import json
import subprocess
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "run_postgresql_smoke_docker.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("run_postgresql_smoke_docker", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_docker_smoke_reports_skipped_when_docker_daemon_is_missing():
    module = _load_script_module()
    module._docker_info = lambda: (False, "daemon unavailable")

    payload = module.run_docker_smoke()

    assert payload["ok"] is False
    assert payload["skipped"] is True
    assert payload["reason"] == "Docker daemon is not available."
    assert payload["detail"] == "daemon unavailable"


def test_run_docker_converts_timeout_to_completed_process(monkeypatch):
    module = _load_script_module()

    def raise_timeout(command, **kwargs):
        raise subprocess.TimeoutExpired(command, timeout=15)

    monkeypatch.setattr(module.subprocess, "run", raise_timeout)

    result = module._run_docker(["info"], timeout=15)

    assert result.returncode == 124
    assert "Docker command timed out" in result.stderr


def test_docker_smoke_starts_container_runs_smoke_and_cleans_up(monkeypatch):
    module = _load_script_module()
    calls = []

    monkeypatch.setattr(module, "_docker_info", lambda: (True, "16.0"))
    monkeypatch.setattr(
        module,
        "_start_container",
        lambda **kwargs: calls.append(("start", kwargs)) or {"container_name": kwargs["container_name"], "image": kwargs["image"]},
    )
    monkeypatch.setattr(module, "_wait_for_tcp", lambda host, port, timeout_seconds: calls.append(("wait", host, port, timeout_seconds)))
    monkeypatch.setattr(
        module,
        "run_smoke",
        lambda database_url: calls.append(("smoke", database_url)) or {"ok": True, "checked": ["alarms"], "checked_at": "now"},
    )
    monkeypatch.setattr(module, "_remove_container", lambda container_name: calls.append(("remove", container_name)) or {"ok": True})

    payload = module.run_docker_smoke(image="postgres:test", port=55433, container_name="pg-smoke-test")

    assert payload["ok"] is True
    assert payload["docker"]["container_name"] == "pg-smoke-test"
    assert payload["docker"]["image"] == "postgres:test"
    assert payload["docker"]["server_version"] == "16.0"
    assert payload["database_url_redacted"].startswith("postgresql://monitor:***@127.0.0.1:55433/monitor")
    assert calls[0][0] == "start"
    assert calls[1] == ("wait", "127.0.0.1", 55433, 30.0)
    assert calls[2][0] == "smoke"
    assert calls[-1] == ("remove", "pg-smoke-test")


def test_docker_smoke_treats_image_pull_failure_as_skipped(monkeypatch):
    module = _load_script_module()

    monkeypatch.setattr(module, "_docker_info", lambda: (True, "29.5.2"))
    monkeypatch.setattr(
        module,
        "_start_container",
        lambda **kwargs: (_ for _ in ()).throw(
            RuntimeError('failed to resolve reference "docker.io/library/postgres:16-alpine": failed to do request')
        ),
    )
    monkeypatch.setattr(module, "_remove_container", lambda container_name: {"ok": True})

    payload = module.run_docker_smoke(container_name="pg-smoke-test")

    assert payload["ok"] is False
    assert payload["skipped"] is True
    assert payload["reason"] == "Docker PostgreSQL image is not available."
    assert "failed to resolve reference" in payload["error"]


def test_docker_smoke_treats_docker_run_timeout_as_skipped(monkeypatch):
    module = _load_script_module()

    monkeypatch.setattr(module, "_docker_info", lambda: (True, "29.5.2"))
    monkeypatch.setattr(
        module,
        "_start_container",
        lambda **kwargs: (_ for _ in ()).throw(
            RuntimeError("Docker command timed out after 60 seconds: docker run -d postgres:18")
        ),
    )
    monkeypatch.setattr(module, "_remove_container", lambda container_name: {"ok": True})

    payload = module.run_docker_smoke(container_name="pg-smoke-test")

    assert payload["ok"] is False
    assert payload["skipped"] is True
    assert payload["reason"] == "Docker PostgreSQL image is not available."
    assert "Docker command timed out" in payload["error"]


def test_docker_smoke_loads_image_tar_before_container_start(monkeypatch, tmp_path):
    module = _load_script_module()
    calls = []
    image_tar = tmp_path / "postgres-16-alpine.tar"
    image_tar.write_text("placeholder", encoding="utf-8")

    monkeypatch.setattr(module, "_docker_info", lambda: (True, "29.5.2"))
    monkeypatch.setattr(
        module,
        "_load_image_tar",
        lambda path: calls.append(("load", path))
        or {
            "tar_path": str(image_tar),
            "stdout": "Loaded image: postgres:16-alpine",
            "stderr": "",
            "loaded_image": "postgres:16-alpine",
        },
    )
    monkeypatch.setattr(
        module,
        "_start_container",
        lambda **kwargs: calls.append(("start", kwargs)) or {"container_name": kwargs["container_name"], "image": kwargs["image"]},
    )
    monkeypatch.setattr(module, "_wait_for_tcp", lambda host, port, timeout_seconds: calls.append(("wait", host, port, timeout_seconds)))
    monkeypatch.setattr(module, "run_smoke", lambda database_url: {"ok": True, "checked": ["alarms"], "checked_at": "now"})
    monkeypatch.setattr(module, "_remove_container", lambda container_name: {"ok": True})

    payload = module.run_docker_smoke(image="fallback:latest", image_tar=str(image_tar), container_name="pg-smoke-test")

    assert payload["ok"] is True
    assert calls[0] == ("load", str(image_tar))
    assert calls[1][0] == "start"
    assert calls[1][1]["image"] == "postgres:16-alpine"
    assert payload["docker"]["image_load"]["loaded_image"] == "postgres:16-alpine"


def test_docker_smoke_main_writes_postgresql_smoke_report(tmp_path, monkeypatch, capsys):
    module = _load_script_module()
    monkeypatch.setattr(
        module,
        "run_docker_smoke",
        lambda **kwargs: {"ok": True, "backend": "postgresql", "checked": ["alarms"], "checked_at": "now"},
    )

    exit_code = module.main(["--output-dir", str(tmp_path)])

    assert exit_code == 0
    report_path = tmp_path / "postgresql-runtime-smoke-report.json"
    assert report_path.exists()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["ok"] is True
    stdout_payload = json.loads(capsys.readouterr().out)
    assert stdout_payload["artifacts"]["json_report_path"] == str(report_path.resolve())
