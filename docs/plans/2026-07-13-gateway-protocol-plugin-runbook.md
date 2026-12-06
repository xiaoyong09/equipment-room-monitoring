# Gateway Protocol Plugin Runbook

## Plugin Directory

Set `MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR` to a directory containing one JSON manifest per protocol.

Descriptor-only manifests are always supported and are safe for planning, UI selection, and delivery packaging. Runtime Python adapters require an explicit safety switch:

```powershell
$env:MONITOR_GATEWAY_PROTOCOL_PLUGIN_ALLOW_CODE = "1"
```

## Manifest Fields

```json
{
  "key": "runtime-demo",
  "label": "Runtime Demo",
  "description": "Runtime adapter manifest",
  "config_template": {
    "endpoint": "demo"
  },
  "polling_supported": true,
  "polling_hint": "Runtime polling",
  "plugin_name": "runtime-pack",
  "implementation_status": "active",
  "enabled": true,
  "adapter_file": "runtime_adapter.py",
  "adapter_class": "RuntimeGatewayAdapter"
}
```

`adapter_file` and `adapter_class` are optional. If they are omitted, or if `MONITOR_GATEWAY_PROTOCOL_PLUGIN_ALLOW_CODE` is not enabled, the protocol is loaded as descriptor-only.

## Adapter Contract

Runtime adapters must subclass `BaseGatewayAdapter` and implement:

- `ingest(gateway, payload) -> dict`
- `poll(gateway) -> dict`
- `test_connection(gateway) -> dict`

The registry applies the manifest descriptor as the external catalog metadata, so the manifest `key` is authoritative even if the Python class uses a placeholder descriptor internally.

## Acceptance Checks

- `GET /api/gateway-protocols` includes the plugin protocol.
- `POST /api/system/gateway-protocols/reload` refreshes the in-process registry after a plugin package is deployed.
- `GET /api/system/gateway-protocols/validation` returns the current configured plugin package validation payload.
- `GET /api/system/gateway-protocols/validation/download` downloads the same validation payload as a JSON release-evidence file.
- Descriptor-only plugins report `"runtime_loaded": false`.
- Runtime plugins loaded under the safety switch report `"runtime_loaded": true`.
- `gateway_adapter_registry.get("<key>").test_connection(...)` executes the plugin adapter method.
- `python scripts/validate_gateway_protocol_package.py --plugin-dir <dir>` reports manifest and adapter validity before deployment.
- Delivery readiness validates the configured directory when `MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR` is set and exposes:
  - `gateway_protocol_plugin_configured`
  - `gateway_protocol_plugin_ok`
  - `gateway_protocol_plugin_manifest_count`
  - `gateway_protocol_plugin_errors`
- Production release readiness includes the plugin package state in both `checks` and `summary`.

## Release Gate

Before a platformized site release:

```powershell
$env:MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR = "<plugin-dir>"
python scripts/validate_gateway_protocol_package.py --plugin-dir $env:MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR
python scripts/verify_production_release.py --config .\config\system.json --registry-root .\assets\models\registry
```

The release can proceed only if the validator reports `"ok": true` and production readiness does not include `gateway_protocol_plugin_ok` in `issues`. Archive the downloaded `/api/system/gateway-protocols/validation/download` JSON together with the production readiness report.
