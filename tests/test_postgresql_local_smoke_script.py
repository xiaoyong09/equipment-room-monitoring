import importlib.util
import json
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "run_postgresql_smoke_local.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("run_postgresql_smoke_local", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_local_smoke_reports_skipped_when_postgresql_binaries_are_missing(monkeypatch):
    module = _load_script_module()
    monkeypatch.setattr(module, "_find_pg_bin", lambda: None)

    payload = module.run_local_smoke()

    assert payload["ok"] is False
    assert payload["skipped"] is True
    assert payload["reason"] == "Local PostgreSQL binaries are not available."


def test_local_smoke_starts_cluster_runs_smoke_and_cleans_up(monkeypatch, tmp_path):
    module = _load_script_module()
    pg_bin = tmp_path / "pg-bin"
    pg_bin.mkdir()
    for exe in ["initdb.exe", "pg_ctl.exe", "psql.exe"]:
        (pg_bin / exe).write_text("", encoding="utf-8")
    calls = []

    class Result:
        def __init__(self, returncode=0):
            self.returncode = returncode
            self.stdout = "ok"
            self.stderr = ""

    monkeypatch.setattr(module, "_find_free_port", lambda port: 55450)
    monkeypatch.setattr(module, "_run", lambda command, timeout=60: calls.append((command, timeout)) or Result())
    monkeypatch.setattr(module, "_run_to_log", lambda command, log_path, timeout=60: calls.append((command, timeout)) or Result())
    monkeypatch.setattr(module, "_wait_for_tcp", lambda host, port, timeout_seconds: calls.append((["wait", host, str(port)], timeout_seconds)))
    monkeypatch.setattr(module, "run_smoke", lambda database_url: {"ok": True, "checked": ["alarms"], "checked_at": "now"})

    payload = module.run_local_smoke(pg_bin=str(pg_bin), output_dir=str(tmp_path / "out"))

    assert payload["ok"] is True
    assert payload["local_postgresql"]["port"] == 55450
    assert payload["database_url_redacted"] == "postgresql://monitor@127.0.0.1:55450/monitor"
    assert any("initdb.exe" in item[0][0] for item in calls)
    assert any("psql.exe" in item[0][0] for item in calls)


def test_local_smoke_main_writes_report(tmp_path, monkeypatch, capsys):
    module = _load_script_module()
    monkeypatch.setattr(module, "run_local_smoke", lambda **kwargs: {"ok": True, "checked": ["alarms"], "checked_at": "now"})

    exit_code = module.main(["--output-dir", str(tmp_path)])

    assert exit_code == 0
    report_path = tmp_path / "postgresql-runtime-smoke-report.json"
    assert report_path.exists()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["ok"] is True
    stdout_payload = json.loads(capsys.readouterr().out)
    assert stdout_payload["artifacts"]["json_report_path"] == str(report_path.resolve())
