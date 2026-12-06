"""Smoke test the equipment-room adapter against the independent ROI service.

This script is intentionally stateless: it does not read or write cameras,
ROI configs, alarms, readings, work orders, or databases. It builds synthetic
ROI requests through the equipment-room adapter and sends them to the service
over HTTP.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.services.roi_recognition_client import (  # noqa: E402
    RoiRecognitionServiceClient,
    build_roi_recognition_batch_request,
)


DEFAULT_VISIONOS_SERVICE_DIR = Path(r"H:\VisionOS Enterprise\services\roi-recognition-service")


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _http_get_json(url: str, timeout: float = 1.0, api_token: str = "") -> Dict[str, Any]:
    headers = {"Accept": "application/json"}
    if api_token:
        headers["Authorization"] = f"Bearer {api_token}"
    request = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8") or "{}")


def _wait_for_health(base_url: str, timeout_seconds: float = 8.0) -> Dict[str, Any]:
    deadline = time.time() + timeout_seconds
    last_error = ""
    while time.time() < deadline:
        try:
            payload = _http_get_json(f"{base_url.rstrip('/')}/health", timeout=1.0)
            if payload.get("ok"):
                return payload
        except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
            last_error = str(exc)
        time.sleep(0.2)
    raise RuntimeError(f"ROI service did not become healthy: {last_error}")


def _start_service(service_dir: Path, port: int, api_token: str = "") -> subprocess.Popen:
    app_path = service_dir / "app.py"
    if not app_path.exists():
        raise FileNotFoundError(f"ROI service app.py not found: {app_path}")
    env = {
        **os.environ,
        "ROI_SERVICE_HOST": "127.0.0.1",
        "ROI_SERVICE_PORT": str(port),
        "ROI_SERVICE_API_TOKEN": api_token,
    }
    return subprocess.Popen(
        [sys.executable, str(app_path)],
        cwd=str(service_dir),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _synthetic_pgm_base64() -> str:
    width = 12
    height = 4
    rows: List[List[int]] = []
    for _ in range(height):
        rows.append([
            220, 220, 220, 220,  # meter ROI: high brightness
            235, 235, 235, 235,  # indicator ROI: on
            40, 40, 230, 230,    # switch ROI: right side bright
        ])
    body = " ".join(str(value) for row in rows for value in row)
    pgm = f"P2\n{width} {height}\n255\n{body}\n".encode("ascii")
    return base64.b64encode(pgm).decode("ascii")


def _build_contract_payload(image_base64: str) -> Dict[str, Any]:
    items = [
        {
            "image_base64": image_base64,
            "roi_type": "meter",
            "roi_config": {
                "id": "smoke-meter",
                "x": 0,
                "y": 0,
                "width": 4,
                "height": 4,
                "meter_type": "analog",
                "scale_min": 0,
                "scale_max": 100,
                "threshold_max": 50,
                "unit": "A",
                "display_precision": 1,
            },
        },
        {
            "image_base64": image_base64,
            "roi_type": "indicator",
            "roi_config": {
                "id": "smoke-indicator",
                "x": 4,
                "y": 0,
                "width": 4,
                "height": 4,
                "brightness_min": 120,
                "normal_state": "off",
            },
        },
        {
            "image_base64": image_base64,
            "roi_type": "switch",
            "roi_config": {
                "id": "smoke-switch",
                "x": 8,
                "y": 0,
                "width": 4,
                "height": 4,
                "normal_state": "auto",
                "states": [
                    {"code": "manual", "label": "manual"},
                    {"code": "auto", "label": "auto"},
                ],
            },
        },
    ]
    return build_roi_recognition_batch_request(items)


def _assert_contract(
    status: Dict[str, Any],
    api_contract: Dict[str, Any],
    openapi_contract: Dict[str, Any],
    metrics: Dict[str, Any],
    response: Dict[str, Any],
) -> List[str]:
    failures: List[str] = []
    if not status.get("ok"):
        failures.append("health status is not ok")
    status_health = status.get("health") if isinstance(status.get("health"), dict) else status
    if status_health.get("schema_version") != "roi.v1":
        failures.append(f"unexpected health schema_version: {status_health.get('schema_version')}")
    if api_contract.get("api_contract_version") != "roi-recognition-service.v1":
        failures.append(f"unexpected api_contract_version: {api_contract.get('api_contract_version')}")
    if api_contract.get("schema_version") != "roi.v1":
        failures.append(f"unexpected contract schema_version: {api_contract.get('schema_version')}")
    contract_endpoints = set(api_contract.get("endpoints") or [])
    for endpoint in [
        "GET /health",
        "GET /api-contract",
        "GET /openapi.json",
        "GET /metrics",
        "POST /roi/recognize/meter",
        "POST /roi/recognize/indicator",
        "POST /roi/recognize/switch",
        "POST /roi/recognize/batch",
    ]:
        if endpoint not in contract_endpoints:
            failures.append(f"contract missing endpoint: {endpoint}")
    if openapi_contract.get("info", {}).get("version") != "roi-recognition-service.v1":
        failures.append("openapi version does not match roi-recognition-service.v1")
    if "/roi/recognize/batch" not in (openapi_contract.get("paths") or {}):
        failures.append("openapi missing /roi/recognize/batch")
    if "/metrics" not in (openapi_contract.get("paths") or {}):
        failures.append("openapi missing /metrics")
    metrics_body = metrics.get("metrics") if isinstance(metrics.get("metrics"), dict) else {}
    if metrics.get("schema_version") != "roi.v1":
        failures.append(f"unexpected metrics schema_version: {metrics.get('schema_version')}")
    if int(metrics_body.get("total_requests") or 0) <= 0:
        failures.append("metrics did not record any HTTP requests")
    metric_endpoints = metrics_body.get("endpoints") if isinstance(metrics_body.get("endpoints"), dict) else {}
    if "POST /roi/recognize/batch" not in metric_endpoints:
        failures.append("metrics did not record POST /roi/recognize/batch")
    result = response.get("result") if isinstance(response.get("result"), dict) else {}
    items = result.get("items") if isinstance(result.get("items"), list) else []
    errors = result.get("errors") if isinstance(result.get("errors"), list) else []
    if not response.get("ok"):
        failures.append("client response is not ok")
    if result.get("ok") is not True:
        failures.append("batch result is not ok")
    if errors:
        failures.append(f"batch returned errors: {errors}")
    if len(items) != 3:
        failures.append(f"expected 3 recognition items, got {len(items)}")

    by_id = {str(item.get("roi_id")): item for item in items if isinstance(item, dict)}
    if by_id.get("smoke-meter", {}).get("state") != "high":
        failures.append("meter ROI did not return high state")
    if by_id.get("smoke-indicator", {}).get("state") != "on":
        failures.append("indicator ROI did not return on state")
    if by_id.get("smoke-switch", {}).get("state") != "auto":
        failures.append("switch ROI did not return auto state")
    return failures


def _write_report(path: Path, report: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def run_smoke(args: argparse.Namespace) -> Dict[str, Any]:
    service_process: Optional[subprocess.Popen] = None
    base_url = str(args.service_url or os.environ.get("ROI_RECOGNITION_SERVICE_URL") or "").rstrip("/")
    try:
        if args.start_service:
            port = int(args.port or _find_free_port())
            service_process = _start_service(Path(args.visionos_service_dir), port, str(args.api_token or ""))
            base_url = f"http://127.0.0.1:{port}"
            health = _wait_for_health(base_url)
        else:
            if not base_url:
                raise RuntimeError("Set ROI_RECOGNITION_SERVICE_URL or pass --start-service.")
            health = _wait_for_health(base_url)

        client = RoiRecognitionServiceClient(
            base_url=base_url,
            timeout_seconds=float(args.timeout),
            api_token=str(args.api_token or ""),
        )
        status = client.status()
        api_contract = _http_get_json(f"{base_url}/api-contract", timeout=float(args.timeout), api_token=str(args.api_token or ""))
        openapi_contract = _http_get_json(f"{base_url}/openapi.json", timeout=float(args.timeout), api_token=str(args.api_token or ""))
        payload = _build_contract_payload(_synthetic_pgm_base64())
        response = client.recognize(payload)
        metrics = _http_get_json(f"{base_url}/metrics", timeout=float(args.timeout), api_token=str(args.api_token or ""))
        failures = _assert_contract(status, api_contract, openapi_contract, metrics, response)
        report = {
            "ok": not failures,
            "base_url": base_url,
            "health": health,
            "status": status,
            "api_contract": api_contract,
            "openapi_summary": {
                "version": openapi_contract.get("info", {}).get("version"),
                "path_count": len(openapi_contract.get("paths") or {}),
                "paths": sorted((openapi_contract.get("paths") or {}).keys()),
            },
            "metrics": {
                "total_requests": (metrics.get("metrics") or {}).get("total_requests"),
                "total_errors": (metrics.get("metrics") or {}).get("total_errors"),
                "endpoints": sorted(((metrics.get("metrics") or {}).get("endpoints") or {}).keys()),
            },
            "request_summary": {
                "schema_version": payload.get("schema_version"),
                "item_count": len(payload.get("items", [])),
                "roi_types": [item.get("roi_type") for item in payload.get("items", [])],
            },
            "response": response,
            "failures": failures,
            "isolation": {
                "writes_business_data": False,
                "uses_http_only": True,
                "imports_visionos_modules": False,
                "uses_synthetic_image": True,
                "api_token_configured": bool(args.api_token),
            },
        }
        if args.report:
            _write_report(Path(args.report), report)
        return report
    finally:
        if service_process is not None:
            service_process.terminate()
            try:
                service_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                service_process.kill()
                service_process.wait(timeout=3)


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test the independent ROI recognition service contract.")
    parser.add_argument("--service-url", default="", help="ROI recognition service base URL.")
    parser.add_argument("--timeout", type=float, default=3.0, help="HTTP timeout seconds.")
    parser.add_argument("--start-service", action="store_true", help="Start the VisionOS ROI service in a subprocess.")
    parser.add_argument("--visionos-service-dir", default=str(DEFAULT_VISIONOS_SERVICE_DIR), help="VisionOS ROI service directory.")
    parser.add_argument("--port", type=int, default=0, help="Port for --start-service. Defaults to a free local port.")
    parser.add_argument("--api-token", default="", help="Optional token used to start and call the ROI service.")
    parser.add_argument("--report", default="", help="Optional JSON report output path.")
    args = parser.parse_args()

    try:
        report = run_smoke(args)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
