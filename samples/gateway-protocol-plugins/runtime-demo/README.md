# Runtime Demo Gateway Plugin

This sample shows the manifest and Python adapter layout expected by the gateway protocol plugin loader.

To validate it:

```powershell
$env:MONITOR_GATEWAY_PROTOCOL_PLUGIN_DIR = (Resolve-Path .\samples\gateway-protocol-plugins\runtime-demo)
$env:MONITOR_GATEWAY_PROTOCOL_PLUGIN_ALLOW_CODE = "1"
python .\scripts\validate_gateway_protocol_package.py --plugin-dir .\samples\gateway-protocol-plugins\runtime-demo
```

The sample is ingest-only. Replace `runtime_adapter.py` with the real MQTT, SNMP, or BACnet adapter implementation before deployment.
