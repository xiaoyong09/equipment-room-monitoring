import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "smoke_postgresql_runtime.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("smoke_postgresql_runtime", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_postgresql_runtime_smoke_script_can_skip_missing_url():
    env = dict(os.environ)
    env.pop("MONITOR_POSTGRESQL_DATABASE_URL", None)

    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--skip-if-missing"],
        cwd=SCRIPT_PATH.parents[1],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["skipped"] is True
    assert payload["ok"] is True


def test_postgresql_runtime_smoke_script_writes_report_when_output_dir_is_set(tmp_path):
    env = dict(os.environ)
    env.pop("MONITOR_POSTGRESQL_DATABASE_URL", None)

    result = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--skip-if-missing", "--output-dir", str(tmp_path)],
        cwd=SCRIPT_PATH.parents[1],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    report_path = tmp_path / "postgresql-runtime-smoke-report.json"
    assert report_path.exists()
    report_payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert report_payload["ok"] is True
    assert report_payload["skipped"] is True
    assert payload["artifacts"]["json_report_path"] == str(report_path.resolve())


def test_postgresql_runtime_smoke_script_runs_core_crud_flow_with_database_service(monkeypatch):
    module = _load_script_module()

    class FakeConnection:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def cursor(self):
            return self

        def execute(self, sql, params=None):
            self.sql = sql
            self.params = params

    class FakeDatabaseService:
        def __init__(self, *args, **kwargs):
            assert kwargs["database_backend"] == "postgresql"
            assert kwargs["database_url"].startswith("postgresql://")
            self.sites = {}
            self.assets = {}
            self.releases = {}
            self.alarms = {}
            self.work_orders = {}
            self.notifications = {}
            self.audit_events = {}
            self.ops_health_refresh_jobs = {}

        def save_asset_site(self, site):
            self.sites[site.id] = site
            return True

        def save_asset_room(self, room):
            return True

        def save_asset_record(self, asset):
            self.assets[asset.id] = asset
            return True

        def save_visual_model_release_record(self, record):
            self.releases[record.id] = record
            return True

        def save_alarm(self, alarm):
            self.alarms[alarm.id] = alarm
            return True

        def save_work_order(self, work_order):
            self.work_orders[work_order.id] = work_order
            return True

        def save_notification_event(self, event):
            self.notifications[event.id] = event
            return True

        def save_audit_event(self, event):
            self.audit_events[event.id] = event
            return True

        def save_ops_health_refresh_job(self, job):
            self.ops_health_refresh_jobs[job.id] = job
            return True

        def get_asset_site(self, site_id):
            return self.sites.get(site_id)

        def get_asset_record(self, asset_id):
            return self.assets.get(asset_id)

        def list_visual_model_release_records(self, model_name="", limit=5):
            return [record for record in self.releases.values() if record.model_name == model_name]

        def get_alarm(self, alarm_id):
            return self.alarms.get(alarm_id)

        def get_work_order_by_alarm(self, alarm_id):
            for work_order in self.work_orders.values():
                if work_order.alarm_id == alarm_id:
                    return work_order
            return None

        def list_notification_events(self, alarm_id="", work_order_id=""):
            return [
                event
                for event in self.notifications.values()
                if (not alarm_id or event.alarm_id == alarm_id) and (not work_order_id or event.work_order_id == work_order_id)
            ]

        def list_audit_events(self, resource_type="", resource_id="", limit=100, offset=0):
            return [
                event
                for event in self.audit_events.values()
                if (not resource_type or event.resource_type == resource_type) and (not resource_id or event.resource_id == resource_id)
            ]

        def get_ops_health_refresh_job(self, job_id):
            return self.ops_health_refresh_jobs.get(job_id)

        def delete_asset_site(self, site_id):
            self.sites.pop(site_id, None)
            return True

        def _get_connection(self):
            return FakeConnection()

    monkeypatch.setattr(module, "DatabaseService", FakeDatabaseService)

    payload = module.run_smoke("postgresql://monitor:secret@db:5432/monitor")

    assert payload["ok"] is True
    assert payload["backend"] == "postgresql"
    assert "visual_model_release_records" in payload["checked"]
    assert "alarms" in payload["checked"]
    assert "work_orders" in payload["checked"]
    assert "notification_events" in payload["checked"]
    assert "audit_events" in payload["checked"]
    assert "ops_health_refresh_jobs" in payload["checked"]
