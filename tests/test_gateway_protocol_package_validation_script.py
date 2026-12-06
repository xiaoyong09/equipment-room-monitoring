import importlib.util
import json
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "validate_gateway_protocol_package.py"


def _load_script_module():
    spec = importlib.util.spec_from_file_location("validate_gateway_protocol_package", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_validate_gateway_protocol_package_reports_manifest_and_runtime_state(tmp_path, monkeypatch):
    module = _load_script_module()
    plugin_dir = tmp_path / "plugins"
    plugin_dir.mkdir()
    (plugin_dir / "runtime_adapter.py").write_text(
        """
from backend.core.gateway_adapter import BaseGatewayAdapter, GatewayAdapterDescriptor


class RuntimeGatewayAdapter(BaseGatewayAdapter):
    descriptor = GatewayAdapterDescriptor(
        key="placeholder",
        label="Placeholder",
        description="placeholder",
        config_template={},
        polling_supported=False,
    )

    def ingest(self, gateway, payload):
        return {"sensors": []}

    def poll(self, gateway):
        return {"sensors": []}

    def test_connection(self, gateway):
        return {"ok": True}
""",
        encoding="utf-8",
    )
    (plugin_dir / "runtime-demo.json").write_text(
        json.dumps(
            {
                "key": "runtime-demo",
                "label": "Runtime Demo",
                "description": "Demo plugin",
                "config_template": {},
                "enabled": True,
                "adapter_file": "runtime_adapter.py",
                "adapter_class": "RuntimeGatewayAdapter",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("MONITOR_GATEWAY_PROTOCOL_PLUGIN_ALLOW_CODE", "1")

    result = module.validate_package(plugin_dir)

    assert result["ok"] is True
    assert result["manifest_count"] == 1
    assert result["runtime_loading_enabled"] is True
    assert result["descriptors"][0]["runtime_loaded"] is True


def test_validate_gateway_protocol_package_rejects_missing_fields(tmp_path):
    module = _load_script_module()
    plugin_dir = tmp_path / "plugins"
    plugin_dir.mkdir()
    (plugin_dir / "broken.json").write_text(json.dumps({"key": "broken"}), encoding="utf-8")

    result = module.validate_package(plugin_dir)

    assert result["ok"] is False
    assert result["errors"][0]["manifest"] == "broken.json"
    assert "missing fields" in result["errors"][0]["error"]


def test_validate_gateway_protocol_package_accepts_sample_pack():
    module = _load_script_module()
    sample_dir = Path(__file__).resolve().parents[1] / "samples" / "gateway-protocol-plugins" / "runtime-demo"

    result = module.validate_package(sample_dir)

    assert result["ok"] is True
    assert result["manifest_count"] == 1
    assert result["manifests"][0]["key"] == "runtime-demo"
