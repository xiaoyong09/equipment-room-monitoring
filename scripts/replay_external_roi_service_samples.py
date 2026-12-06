"""Replay ROI samples through the independent ROI recognition service.

The replay path is HTTP-only and does not write business data. It is intended
for dual-project contract acceptance before real camera access is available.
"""

from __future__ import annotations

import argparse
import base64
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional
import urllib.error
import urllib.request


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.services.roi_recognition_client import (  # noqa: E402
    RoiRecognitionServiceClient,
    build_roi_recognition_batch_request,
)
from scripts.replay_roi_samples import replay_sample as replay_local_sample  # noqa: E402


DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "samples" / "external-roi-service" / "manifest.json"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "logs" / "external-roi-service-replay"
DEFAULT_VISIONOS_SERVICE_DIR = Path(r"H:\VisionOS Enterprise\services\roi-recognition-service")


def load_manifest(path: str | Path = DEFAULT_MANIFEST_PATH) -> Dict[str, Any]:
    manifest_path = Path(path).resolve()
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    if int(payload.get("schema_version", 0)) != 1:
        raise ValueError("external ROI service replay manifest schema_version must be 1.")
    if not isinstance(payload.get("samples"), list):
        raise ValueError("external ROI service replay manifest must contain samples.")
    payload["_manifest_path"] = str(manifest_path)
    return payload


def _resolve_asset(manifest_path: Path, raw_path: str) -> Path:
    candidate = Path(str(raw_path or "").strip())
    if candidate.is_absolute():
        return candidate
    return (manifest_path.parent / candidate).resolve()


def _image_base64(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(f"sample image not found: {path}")
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _http_get_json(url: str, timeout: float = 1.0) -> Dict[str, Any]:
    with urllib.request.urlopen(url, timeout=timeout) as response:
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


def _start_service(service_dir: Path, port: int) -> subprocess.Popen:
    app_path = service_dir / "app.py"
    if not app_path.exists():
        raise FileNotFoundError(f"ROI service app.py not found: {app_path}")
    env = {
        **os.environ,
        "ROI_SERVICE_HOST": "127.0.0.1",
        "ROI_SERVICE_PORT": str(port),
    }
    return subprocess.Popen(
        [sys.executable, str(app_path)],
        cwd=str(service_dir),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _sample_to_request_item(manifest_path: Path, sample: Dict[str, Any]) -> Dict[str, Any]:
    roi = dict(sample.get("roi") or {})
    roi_type = str(sample.get("roi_type") or "").strip()
    image_path = _resolve_asset(manifest_path, str(sample.get("image") or ""))
    return {
        "image_base64": _image_base64(image_path),
        "roi_type": roi_type,
        "roi_config": roi,
        "overrides": sample.get("overrides") if isinstance(sample.get("overrides"), dict) else None,
    }


def _failure_reason(expected: Dict[str, Any], actual: Dict[str, Any]) -> str:
    expected_state = str(expected.get("state") or "").strip()
    actual_state = str(actual.get("state") or "").strip()
    if expected_state and actual_state != expected_state:
        return f"state_mismatch expected={expected_state} actual={actual_state}"
    if expected.get("value") is not None:
        actual_value = actual.get("value")
        if actual_value is None:
            return "value_unavailable"
        try:
            actual_number = float(actual_value)
            expected_number = float(expected["value"])
        except (TypeError, ValueError):
            return ""
        tolerance = float(expected.get("tolerance", 0.0) or 0.0)
        error = abs(actual_number - expected_number)
        if error > tolerance:
            return f"value_error {error:.3f} exceeds tolerance {tolerance:.3f}"
    if actual.get("state") == "unavailable":
        return "recognition_unavailable"
    return ""


def _result_by_id(response: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    result = response.get("result") if isinstance(response.get("result"), dict) else {}
    items = result.get("items") if isinstance(result.get("items"), list) else []
    return {
        str(item.get("roi_id")): item
        for item in items
        if isinstance(item, dict) and str(item.get("roi_id") or "").strip()
    }


def _local_result_status(local_result: Dict[str, Any] | None) -> str:
    if not local_result:
        return "not_run"
    return str(local_result.get("status") or "").strip() or ("passed" if local_result.get("passed") else "failed")


def _build_roi_type_summary(results: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    summary: Dict[str, Dict[str, Any]] = {}
    for result in results:
        roi_type = str(result.get("roi_type") or "").strip() or "unknown"
        local_result = result.get("local_result") if isinstance(result.get("local_result"), dict) else {}
        bucket = summary.setdefault(
            roi_type,
            {
                "total": 0,
                "passed": 0,
                "failed": 0,
                "local_total": 0,
                "local_passed": 0,
                "local_failed": 0,
                "local_unavailable": 0,
                "compare_agreement": 0,
                "compare_disagreement": 0,
            },
        )
        bucket["total"] += 1
        if result.get("passed"):
            bucket["passed"] += 1
        else:
            bucket["failed"] += 1

        local_status = _local_result_status(local_result)
        if local_status == "not_run":
            bucket["local_unavailable"] += 1
            continue

        bucket["local_total"] += 1
        if bool(local_result.get("passed")):
            bucket["local_passed"] += 1
        else:
            bucket["local_failed"] += 1
        if bool(local_result.get("passed")) == bool(result.get("passed")):
            bucket["compare_agreement"] += 1
        else:
            bucket["compare_disagreement"] += 1
    return summary


def _build_local_compare_summary(results: List[Dict[str, Any]], include_local: bool) -> Dict[str, Any]:
    if not include_local:
        return {
            "enabled": False,
            "total": 0,
            "passed": 0,
            "failed": 0,
            "unavailable": 0,
            "agreement": 0,
            "disagreement": 0,
            "coverage_rate": 0.0,
            "agreement_rate": 0.0,
        }

    local_total = 0
    local_passed = 0
    local_failed = 0
    local_unavailable = 0
    agreement = 0
    disagreement = 0
    for result in results:
        local_result = result.get("local_result") if isinstance(result.get("local_result"), dict) else {}
        local_status = _local_result_status(local_result)
        if local_status == "not_run":
            local_unavailable += 1
            continue
        local_total += 1
        if bool(local_result.get("passed")):
            local_passed += 1
        else:
            local_failed += 1
        if bool(local_result.get("passed")) == bool(result.get("passed")):
            agreement += 1
        else:
            disagreement += 1

    coverage_rate = (local_total / len(results)) if results else 0.0
    agreement_rate = (agreement / local_total) if local_total else 0.0
    return {
        "enabled": True,
        "total": local_total,
        "passed": local_passed,
        "failed": local_failed,
        "unavailable": local_unavailable,
        "agreement": agreement,
        "disagreement": disagreement,
        "coverage_rate": coverage_rate,
        "agreement_rate": agreement_rate,
    }


def _build_local_compare_quality_gate_summary(local_compare: Dict[str, Any], include_local: bool) -> Dict[str, Any]:
    if not include_local:
        return {
            "enabled": False,
            "ready": False,
            "min_coverage_rate": 1.0,
            "min_agreement_rate": 1.0,
            "coverage_rate": 0.0,
            "agreement_rate": 0.0,
            "unavailable": 0,
            "disagreement": 0,
        }

    coverage_rate = float(local_compare.get("coverage_rate") or 0.0)
    agreement_rate = float(local_compare.get("agreement_rate") or 0.0)
    unavailable = int(local_compare.get("unavailable") or 0)
    disagreement = int(local_compare.get("disagreement") or 0)
    ready = unavailable == 0 and disagreement == 0 and coverage_rate >= 1.0 and agreement_rate >= 1.0
    return {
        "enabled": True,
        "ready": ready,
        "min_coverage_rate": 1.0,
        "min_agreement_rate": 1.0,
        "coverage_rate": round(coverage_rate, 4),
        "agreement_rate": round(agreement_rate, 4),
        "unavailable": unavailable,
        "disagreement": disagreement,
    }


def _local_result_by_id(manifest_path: Path, samples: List[Dict[str, Any]], enabled: bool) -> Dict[str, Dict[str, Any]]:
    if not enabled:
        return {}
    results = {}
    for sample in samples:
        roi = dict(sample.get("roi") or {})
        roi_id = str(roi.get("id") or sample.get("id") or "").strip()
        try:
            local = replay_local_sample(manifest_path, dict(sample))
        except Exception as exc:
            local = {
                "sample_id": sample.get("id"),
                "roi_type": sample.get("roi_type"),
                "actual": {"state": "unavailable", "value": None, "error": str(exc)},
                "passed": False,
                "failure_reason": f"local_replay_error {exc}",
            }
        results[roi_id] = local
    return results


def build_replay_report(
    manifest: Dict[str, Any],
    status: Dict[str, Any],
    response: Dict[str, Any],
    *,
    include_local: bool = False,
) -> Dict[str, Any]:
    manifest_path = Path(manifest["_manifest_path"])
    by_id = _result_by_id(response)
    local_by_id = _local_result_by_id(manifest_path, list(manifest["samples"]), include_local)
    results = []
    for sample in manifest["samples"]:
        roi = dict(sample.get("roi") or {})
        roi_id = str(roi.get("id") or sample.get("id") or "").strip()
        expected = dict(sample.get("expected") or {})
        actual = by_id.get(roi_id, {})
        failure_reason = _failure_reason(expected, actual) if actual else "missing_result"
        passed = failure_reason == ""
        local_replay = local_by_id.get(roi_id)
        local_result = local_replay if local_replay else {
            "status": "not_run",
            "reason": "local_engine_replay_not_enabled_for_external_service_report",
        }
        acceptance_row = {
            "roi_type": sample.get("roi_type"),
            "truth_state": expected.get("state"),
            "truth_value": expected.get("value"),
            "local_result": local_result,
            "external_result": {
                "state": actual.get("state"),
                "value": actual.get("value"),
                "confidence": actual.get("confidence"),
            },
            "error": failure_reason,
            "acceptable": passed,
        }
        results.append({
            "sample_id": sample.get("id"),
            "roi_id": roi_id,
            "roi_type": sample.get("roi_type"),
            "image": sample.get("image"),
            "challenge_tags": list(sample.get("challenge_tags") or []),
            "expected": expected,
            "actual": actual,
            "external_result": actual,
            "local_result": local_result,
            "acceptance_row": acceptance_row,
            "passed": passed,
            "failure_reason": failure_reason,
        })
    failed = [item for item in results if not item["passed"]]
    result_payload = response.get("result") if isinstance(response.get("result"), dict) else {}
    errors = result_payload.get("errors") if isinstance(result_payload.get("errors"), list) else []
    local_compare = _build_local_compare_summary(results, include_local)
    local_compare_quality_gate = _build_local_compare_quality_gate_summary(local_compare, include_local)
    by_roi_type = _build_roi_type_summary(results)
    return {
        "ok": not failed and response.get("ok") is True and not errors,
        "checked_at": datetime.now(UTC).isoformat(),
        "manifest_path": str(manifest_path),
        "sample_set": manifest.get("sample_set", ""),
        "status": status,
        "summary": {
            "total": len(results),
            "passed": len(results) - len(failed),
            "failed": len(failed),
            "service_errors": len(errors),
            "local_compare_enabled": bool(include_local),
            "local_compare_total": int(local_compare.get("total") or 0),
            "local_compare_passed": int(local_compare.get("passed") or 0),
            "local_compare_failed": int(local_compare.get("failed") or 0),
            "local_compare_unavailable": int(local_compare.get("unavailable") or 0),
            "local_compare_agreement": int(local_compare.get("agreement") or 0),
            "local_compare_disagreement": int(local_compare.get("disagreement") or 0),
            "local_compare_coverage_rate": round(float(local_compare.get("coverage_rate") or 0.0), 4),
            "local_compare_agreement_rate": round(float(local_compare.get("agreement_rate") or 0.0), 4),
            "local_compare_quality_gate": local_compare_quality_gate,
            "by_roi_type": by_roi_type,
        },
        "results": results,
        "acceptance_table": [item["acceptance_row"] for item in results],
        "service_errors": errors,
        "local_compare_enabled": include_local,
        "isolation": {
            "writes_business_data": False,
            "uses_http_only": True,
            "imports_visionos_modules": False,
        },
    }


def render_markdown_report(report: Dict[str, Any]) -> str:
    summary = report.get("summary") or {}
    by_roi_type = summary.get("by_roi_type") if isinstance(summary.get("by_roi_type"), dict) else {}
    local_compare_quality_gate = (
        summary.get("local_compare_quality_gate")
        if isinstance(summary.get("local_compare_quality_gate"), dict)
        else {}
    )
    local_compare_enabled = bool(summary.get("local_compare_enabled"))
    local_compare_gate_state = "DISABLED"
    if local_compare_enabled:
        local_compare_gate_state = "READY" if local_compare_quality_gate.get("ready") else "BLOCKED"
    lines = [
        "# External ROI Service Replay Report",
        "",
        f"- Status: `{'PASS' if report.get('ok') else 'FAIL'}`",
        f"- Sample set: `{report.get('sample_set', '')}`",
        f"- Total: `{summary.get('total', 0)}`",
        f"- Failed: `{summary.get('failed', 0)}`",
        f"- Service errors: `{summary.get('service_errors', 0)}`",
        f"- Local compare: `{ 'ENABLED' if local_compare_enabled else 'DISABLED' }`",
        f"- Local compare gate: `{local_compare_gate_state}`",
        f"- Local compare coverage: `{summary.get('local_compare_passed', 0) + summary.get('local_compare_failed', 0)}/{summary.get('total', 0)}`",
        f"- Local compare coverage rate: `{round(float(summary.get('local_compare_coverage_rate', 0.0)) * 100, 2)}%`",
        f"- Local compare agreement rate: `{round(float(summary.get('local_compare_agreement_rate', 0.0)) * 100, 2)}%`",
        "",
        "| Sample | Type | Truth | Local Result | External Result | Acceptable | Error |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for item in report.get("results") or []:
        row = item.get("acceptance_row") or {}
        lines.append(
            "| {sample} | {roi_type} | `{truth}` | `{local}` | `{external}` | {acceptable} | {error} |".format(
                sample=item.get("sample_id", ""),
                roi_type=item.get("roi_type", ""),
                truth=json.dumps({
                    "state": row.get("truth_state"),
                    "value": row.get("truth_value"),
                }, ensure_ascii=False),
                local=json.dumps(row.get("local_result") or {}, ensure_ascii=False),
                external=json.dumps(row.get("external_result") or {}, ensure_ascii=False),
                acceptable="PASS" if row.get("acceptable") else "FAIL",
                error=row.get("error") or "",
            )
        )
    if by_roi_type:
        lines.extend([
            "",
            "## By ROI Type",
            "",
            "| ROI Type | Total | Passed | Failed | Local Passed | Local Failed | Agreement |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ])
        for roi_type, item in sorted(by_roi_type.items()):
            lines.append(
                "| {roi_type} | {total} | {passed} | {failed} | {local_passed} | {local_failed} | {agreement} |".format(
                    roi_type=roi_type,
                    total=item.get("total", 0),
                    passed=item.get("passed", 0),
                    failed=item.get("failed", 0),
                    local_passed=item.get("local_passed", 0),
                    local_failed=item.get("local_failed", 0),
                    agreement=item.get("compare_agreement", 0),
                )
            )
    lines.extend([
        "",
        "## Isolation",
        "",
        "- HTTP only: `true`",
        "- Business writes: `false`",
        "- VisionOS module imports: `false`",
        "",
    ])
    return "\n".join(lines)


def write_report(report: Dict[str, Any], output_dir: str | Path) -> Dict[str, str]:
    target_dir = Path(output_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    json_path = target_dir / "external-roi-service-replay-report.json"
    markdown_path = target_dir / "external-roi-service-replay-report.md"
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(report), encoding="utf-8")
    return {"json": str(json_path), "markdown": str(markdown_path)}


def run_replay(args: argparse.Namespace) -> Dict[str, Any]:
    process: Optional[subprocess.Popen] = None
    base_url = str(args.service_url or os.environ.get("ROI_RECOGNITION_SERVICE_URL") or "").rstrip("/")
    try:
        if args.start_service:
            port = int(args.port or _find_free_port())
            process = _start_service(Path(args.visionos_service_dir), port)
            base_url = f"http://127.0.0.1:{port}"
        if not base_url:
            raise RuntimeError("Set ROI_RECOGNITION_SERVICE_URL or pass --start-service.")
        _wait_for_health(base_url)

        manifest = load_manifest(args.manifest)
        manifest_path = Path(manifest["_manifest_path"])
        request_items = [_sample_to_request_item(manifest_path, dict(sample)) for sample in manifest["samples"]]
        payload = build_roi_recognition_batch_request(request_items)
        client = RoiRecognitionServiceClient(base_url=base_url, timeout_seconds=float(args.timeout))
        status = client.status()
        if args.per_sample:
            items = []
            errors = []
            for index, request_item in enumerate(payload["items"]):
                try:
                    item_response = client.recognize(request_item)
                    result = item_response.get("result") if isinstance(item_response.get("result"), dict) else {}
                    if result:
                        items.append(result)
                    else:
                        errors.append(
                            {
                                "index": index,
                                "code": "empty_response",
                                "error": "external ROI service returned an empty response",
                            }
                        )
                except Exception as exc:
                    roi = dict(manifest["samples"][index].get("roi") or {})
                    errors.append(
                        {
                            "index": index,
                            "roi_id": str(roi.get("id") or manifest["samples"][index].get("id") or ""),
                            "code": "request_failed",
                            "error": str(exc),
                        }
                    )
            response = {
                "ok": not errors,
                "result": {
                    "items": items,
                    "errors": errors,
                },
            }
        else:
            response = client.recognize(payload)
        report = build_replay_report(manifest, status, response, include_local=bool(args.include_local))
        report["base_url"] = base_url
        return report
    finally:
        if process is not None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Replay ROI samples through the independent ROI service.")
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST_PATH))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--service-url", default="")
    parser.add_argument("--timeout", type=float, default=3.0)
    parser.add_argument("--start-service", action="store_true")
    parser.add_argument("--visionos-service-dir", default=str(DEFAULT_VISIONOS_SERVICE_DIR))
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--per-sample", action="store_true", help="Send one HTTP request per ROI sample instead of a batch request.")
    parser.add_argument("--include-local", action="store_true", help="Also run local equipment-room ROI replay and include results.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = run_replay(args)
        output = write_report(report, args.output_dir)
        print(json.dumps({**report["summary"], "ok": report["ok"], "output": output}, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
