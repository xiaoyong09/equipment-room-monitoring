from backend.core.gateway_adapter import BaseGatewayAdapter, GatewayAdapterDescriptor


class RuntimeDemoGatewayAdapter(BaseGatewayAdapter):
    descriptor = GatewayAdapterDescriptor(
        key="runtime-demo",
        label="Runtime Demo",
        description="Sample runtime plugin for gateway protocol packaging.",
        config_template={},
        polling_supported=False,
    )

    def ingest(self, gateway, payload: dict) -> dict:
        return {
            "reported_at": payload.get("reported_at"),
            "sensors": list(payload.get("sensors") or []),
        }

    def poll(self, gateway) -> dict:
        raise NotImplementedError("Sample runtime demo plugin is ingest-only.")

    def test_connection(self, gateway) -> dict:
        return {"ok": True, "detail": "runtime demo adapter loaded"}
