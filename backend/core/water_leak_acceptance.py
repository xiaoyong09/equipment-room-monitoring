"""Water leak acceptance report persistence and packaging helpers."""

from __future__ import annotations

import html
import json
import re
import shutil
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Dict

from docx import Document
from docx.oxml.ns import qn
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


BASELINE_STATUS_TEXT = {
    "captured": "Captured",
    "missing": "Missing baseline",
    "file_missing": "Baseline file missing",
    "disabled": "Disabled",
    "no_roi": "No ROI",
}

ARTIFACT_FILENAMES = {
    "json": "report.json",
    "markdown": "report.md",
    "md": "report.md",
    "docx": "report.docx",
    "pdf": "report.pdf",
}

PDF_FONT_NAME = "STSong-Light"
pdfmetrics.registerFont(UnicodeCIDFont(PDF_FONT_NAME))


def _normalize_text(value: Any) -> str:
    return str(value or "").strip()


def _safe_report_name(value: Any) -> str:
    name = _normalize_text(value)
    if name:
        return name
    return "Water Leak Acceptance Report"


def _reports_root(output_root: Path) -> Path:
    output_root.mkdir(parents=True, exist_ok=True)
    return output_root


def _history_index_path(root: Path) -> Path:
    return root / "index.json"


def _load_index(root: Path) -> list[dict]:
    path = _history_index_path(root)
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _save_index(root: Path, items: list[dict]) -> None:
    _history_index_path(root).write_text(
        json.dumps(items, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _parse_iso_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    return datetime.now(UTC)


def _resolve_report_dir(root: Path, record: dict) -> Path:
    report_dir = Path(_normalize_text(record.get("report_dir"))).resolve()
    try:
        report_dir.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"unsafe report dir: {report_dir}") from exc
    return report_dir


def _make_report_id() -> str:
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"wla-{timestamp}-{uuid.uuid4().hex[:8]}"


def _report_dir(root: Path, report_id: str) -> Path:
    target = root / report_id
    target.mkdir(parents=True, exist_ok=True)
    return target


def _normalize_dict(value: Any) -> dict:
    if isinstance(value, dict):
        return dict(value)
    return {}


def _normalize_list(value: Any) -> list:
    if isinstance(value, list):
        return list(value)
    return []


def normalize_report(report: Dict[str, Any]) -> dict:
    metadata = _normalize_dict(report.get("metadata"))
    summary = _normalize_dict(report.get("summary"))
    normalized = {
        "report_type": _normalize_text(report.get("report_type")) or "water_leak_acceptance",
        "checked_at": _normalize_text(report.get("checked_at")) or datetime.now(UTC).isoformat(),
        "overall_status": _normalize_text(report.get("overall_status")) or "manual_pending",
        "metadata": {
            "report_name": _safe_report_name(metadata.get("report_name")),
            "room_name": _normalize_text(metadata.get("room_name")),
            "operator": _normalize_text(metadata.get("operator")),
            "reviewer": _normalize_text(metadata.get("reviewer")),
            "notes": _normalize_text(metadata.get("notes")),
        },
        "summary": {
            "selected_camera_count": int(summary.get("selected_camera_count", 0) or 0),
            "total_roi_count": int(summary.get("total_roi_count", 0) or 0),
            "captured_roi_count": int(summary.get("captured_roi_count", 0) or 0),
            "pending_roi_count": int(summary.get("pending_roi_count", 0) or 0),
            "file_missing_count": int(summary.get("file_missing_count", 0) or 0),
            "disabled_roi_count": int(summary.get("disabled_roi_count", 0) or 0),
            "no_roi_camera_count": int(summary.get("no_roi_camera_count", 0) or 0),
        },
        "commissioning_summary": _normalize_dict(report.get("commissioning_summary")),
        "checklist": [],
        "rows": [],
    }

    for item in _normalize_list(report.get("checklist")):
        data = _normalize_dict(item)
        normalized["checklist"].append(
            {
                "id": _normalize_text(data.get("id")),
                "label": _normalize_text(data.get("label")) or _normalize_text(data.get("id")),
                "status": _normalize_text(data.get("status")) or "pending",
                "note": _normalize_text(data.get("note")),
            }
        )

    for row in _normalize_list(report.get("rows")):
        data = _normalize_dict(row)
        status = _normalize_text(data.get("baseline_status"))
        normalized["rows"].append(
            {
                "camera_id": _normalize_text(data.get("camera_id")),
                "camera_name": _normalize_text(data.get("camera_name")),
                "room": _normalize_text(data.get("room")),
                "location": _normalize_text(data.get("location")),
                "roi_id": _normalize_text(data.get("roi_id")),
                "roi_name": _normalize_text(data.get("roi_name")),
                "baseline_status": status,
                "baseline_status_text": _normalize_text(data.get("baseline_status_text")) or BASELINE_STATUS_TEXT.get(status, status),
                "baseline_captured_at": _normalize_text(data.get("baseline_captured_at")),
                "diff_threshold": data.get("diff_threshold"),
                "change_ratio_threshold": data.get("change_ratio_threshold"),
                "last_audit_action": _normalize_text(data.get("last_audit_action")),
                "last_audit_operator": _normalize_text(data.get("last_audit_operator")),
                "last_audit_at": _normalize_text(data.get("last_audit_at")),
            }
        )

    return normalized


def render_markdown_report(report: dict) -> str:
    meta = _normalize_dict(report.get("metadata"))
    summary = _normalize_dict(report.get("summary"))
    lines = [
        "# Water Leak Acceptance Report",
        "",
        f"- Report Name: `{_safe_report_name(meta.get('report_name'))}`",
        f"- Room Name: `{_normalize_text(meta.get('room_name'))}`",
        f"- Operator: `{_normalize_text(meta.get('operator'))}`",
        f"- Reviewer: `{_normalize_text(meta.get('reviewer'))}`",
        f"- Checked At: `{_normalize_text(report.get('checked_at'))}`",
        f"- Overall Status: `{_normalize_text(report.get('overall_status'))}`",
        "",
        "## Summary",
        "",
        f"- selected_camera_count: `{int(summary.get('selected_camera_count', 0) or 0)}`",
        f"- total_roi_count: `{int(summary.get('total_roi_count', 0) or 0)}`",
        f"- captured_roi_count: `{int(summary.get('captured_roi_count', 0) or 0)}`",
        f"- pending_roi_count: `{int(summary.get('pending_roi_count', 0) or 0)}`",
        f"- file_missing_count: `{int(summary.get('file_missing_count', 0) or 0)}`",
        f"- disabled_roi_count: `{int(summary.get('disabled_roi_count', 0) or 0)}`",
        f"- no_roi_camera_count: `{int(summary.get('no_roi_camera_count', 0) or 0)}`",
        "",
        "## Checklist",
        "",
    ]

    for item in _normalize_list(report.get("checklist")):
        data = _normalize_dict(item)
        lines.append(f"- `{_normalize_text(data.get('id'))}` [{_normalize_text(data.get('status'))}] {_normalize_text(data.get('label'))}")
        note = _normalize_text(data.get("note"))
        if note:
            lines.append(f"  note: {note}")

    lines.extend(["", "## ROI Summary", ""])
    for row in _normalize_list(report.get("rows")):
        data = _normalize_dict(row)
        status_text = _normalize_text(data.get("baseline_status_text")) or BASELINE_STATUS_TEXT.get(_normalize_text(data.get("baseline_status")), "")
        lines.append(f"- {_normalize_text(data.get('camera_name')) or _normalize_text(data.get('camera_id'))} / {_normalize_text(data.get('roi_name')) or '-'} / {status_text}")
        lines.append(
            "  room: "
            f"{_normalize_text(data.get('room')) or '-'} | "
            f"location: {_normalize_text(data.get('location')) or '-'} | "
            f"captured_at: {_normalize_text(data.get('baseline_captured_at')) or '-'}"
        )

    notes = _normalize_text(meta.get("notes"))
    if notes:
        lines.extend(["", "## Notes", "", notes])

    return "\n".join(lines) + "\n"


def _apply_docx_fonts(document: Document) -> None:
    for style_name in ("Normal", "Heading 1", "Heading 2", "Heading 3", "Title"):
        if style_name not in document.styles:
            continue
        style = document.styles[style_name]
        style.font.name = "Microsoft YaHei"
        if style._element.rPr is not None:
            style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")


def _write_docx_report(report: dict, output_path: Path) -> None:
    document = Document()
    _apply_docx_fonts(document)
    meta = _normalize_dict(report.get("metadata"))
    summary = _normalize_dict(report.get("summary"))

    document.add_heading("Water Leak Acceptance Report", level=0)
    document.add_paragraph(f"Report Name: {_safe_report_name(meta.get('report_name'))}")
    document.add_paragraph(f"Room Name: {_normalize_text(meta.get('room_name'))}")
    document.add_paragraph(f"Operator: {_normalize_text(meta.get('operator'))}")
    document.add_paragraph(f"Reviewer: {_normalize_text(meta.get('reviewer'))}")
    document.add_paragraph(f"Checked At: {_normalize_text(report.get('checked_at'))}")
    document.add_paragraph(f"Overall Status: {_normalize_text(report.get('overall_status'))}")

    document.add_heading("Summary", level=1)
    summary_table = document.add_table(rows=1, cols=2)
    summary_table.style = "Table Grid"
    summary_table.rows[0].cells[0].text = "Metric"
    summary_table.rows[0].cells[1].text = "Value"
    for key in (
        "selected_camera_count",
        "total_roi_count",
        "captured_roi_count",
        "pending_roi_count",
        "file_missing_count",
        "disabled_roi_count",
        "no_roi_camera_count",
    ):
        row = summary_table.add_row().cells
        row[0].text = key
        row[1].text = str(summary.get(key, 0) or 0)

    document.add_heading("Checklist", level=1)
    checklist_table = document.add_table(rows=1, cols=4)
    checklist_table.style = "Table Grid"
    headers = checklist_table.rows[0].cells
    headers[0].text = "ID"
    headers[1].text = "Label"
    headers[2].text = "Status"
    headers[3].text = "Note"
    for item in _normalize_list(report.get("checklist")):
        data = _normalize_dict(item)
        row = checklist_table.add_row().cells
        row[0].text = _normalize_text(data.get("id"))
        row[1].text = _normalize_text(data.get("label"))
        row[2].text = _normalize_text(data.get("status"))
        row[3].text = _normalize_text(data.get("note"))

    document.add_heading("ROI Summary", level=1)
    roi_table = document.add_table(rows=1, cols=6)
    roi_table.style = "Table Grid"
    roi_headers = roi_table.rows[0].cells
    for index, label in enumerate(("Camera", "Room", "Location", "ROI", "Status", "Captured At")):
        roi_headers[index].text = label
    for item in _normalize_list(report.get("rows")):
        data = _normalize_dict(item)
        row = roi_table.add_row().cells
        row[0].text = _normalize_text(data.get("camera_name")) or _normalize_text(data.get("camera_id"))
        row[1].text = _normalize_text(data.get("room"))
        row[2].text = _normalize_text(data.get("location"))
        row[3].text = _normalize_text(data.get("roi_name"))
        row[4].text = _normalize_text(data.get("baseline_status_text")) or BASELINE_STATUS_TEXT.get(_normalize_text(data.get("baseline_status")), "")
        row[5].text = _normalize_text(data.get("baseline_captured_at"))

    notes = _normalize_text(meta.get("notes"))
    if notes:
        document.add_heading("Notes", level=1)
        document.add_paragraph(notes)

    document.save(str(output_path))


def _paragraph(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(html.escape(text or ""), style)


def _table(data: list[list[Any]], col_widths: list[float]) -> Table:
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), PDF_FONT_NAME),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("LEADING", (0, 0), (-1, -1), 12),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _write_pdf_report(report: dict, output_path: Path) -> None:
    meta = _normalize_dict(report.get("metadata"))
    summary = _normalize_dict(report.get("summary"))
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "WaterLeakTitle",
        parent=styles["Title"],
        fontName=PDF_FONT_NAME,
        fontSize=18,
        leading=24,
    )
    heading_style = ParagraphStyle(
        "WaterLeakHeading",
        parent=styles["Heading2"],
        fontName=PDF_FONT_NAME,
        fontSize=13,
        leading=18,
        spaceBefore=8,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "WaterLeakBody",
        parent=styles["BodyText"],
        fontName=PDF_FONT_NAME,
        fontSize=10,
        leading=14,
    )

    story = [
        _paragraph("Water Leak Acceptance Report", title_style),
        Spacer(1, 4 * mm),
        _paragraph(f"Report Name: {_safe_report_name(meta.get('report_name'))}", body_style),
        _paragraph(f"Room Name: {_normalize_text(meta.get('room_name'))}", body_style),
        _paragraph(f"Operator: {_normalize_text(meta.get('operator'))}", body_style),
        _paragraph(f"Reviewer: {_normalize_text(meta.get('reviewer'))}", body_style),
        _paragraph(f"Checked At: {_normalize_text(report.get('checked_at'))}", body_style),
        _paragraph(f"Overall Status: {_normalize_text(report.get('overall_status'))}", body_style),
        Spacer(1, 4 * mm),
        _paragraph("Summary", heading_style),
        _table(
            [["Metric", "Value"]]
            + [[key, str(summary.get(key, 0) or 0)] for key in (
                "selected_camera_count",
                "total_roi_count",
                "captured_roi_count",
                "pending_roi_count",
                "file_missing_count",
                "disabled_roi_count",
                "no_roi_camera_count",
            )],
            [65 * mm, 35 * mm],
        ),
        Spacer(1, 4 * mm),
        _paragraph("Checklist", heading_style),
        _table(
            [["ID", "Label", "Status", "Note"]]
            + [[
                _normalize_text(item.get("id")),
                _normalize_text(item.get("label")),
                _normalize_text(item.get("status")),
                _normalize_text(item.get("note")),
            ] for item in _normalize_list(report.get("checklist"))],
            [34 * mm, 58 * mm, 24 * mm, 54 * mm],
        ),
        Spacer(1, 4 * mm),
        _paragraph("ROI Summary", heading_style),
        _table(
            [["Camera", "Room", "Location", "ROI", "Status", "Captured At"]]
            + [[
                _normalize_text(item.get("camera_name")) or _normalize_text(item.get("camera_id")),
                _normalize_text(item.get("room")),
                _normalize_text(item.get("location")),
                _normalize_text(item.get("roi_name")),
                _normalize_text(item.get("baseline_status_text")) or BASELINE_STATUS_TEXT.get(_normalize_text(item.get("baseline_status")), ""),
                _normalize_text(item.get("baseline_captured_at")),
            ] for item in _normalize_list(report.get("rows"))],
            [28 * mm, 24 * mm, 34 * mm, 26 * mm, 24 * mm, 34 * mm],
        ),
    ]

    notes = _normalize_text(meta.get("notes"))
    if notes:
        story.extend(
            [
                Spacer(1, 4 * mm),
                _paragraph("Notes", heading_style),
                _paragraph(notes, body_style),
            ]
        )

    document = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )
    document.build(story)


def _artifact_metadata(path: Path, available: bool, error: str = "") -> dict:
    return {
        "available": available,
        "path": str(path),
        "name": path.name,
        "size_bytes": path.stat().st_size if available and path.exists() else 0,
        "error": error,
    }


def save_report(report: Dict[str, Any], output_root) -> dict:
    root = _reports_root(Path(output_root).resolve())
    normalized = normalize_report(report)
    saved_at = datetime.now(UTC).isoformat()
    report_id = _make_report_id()
    report_dir = _report_dir(root, report_id)

    json_path = report_dir / ARTIFACT_FILENAMES["json"]
    markdown_path = report_dir / ARTIFACT_FILENAMES["markdown"]
    docx_path = report_dir / ARTIFACT_FILENAMES["docx"]
    pdf_path = report_dir / ARTIFACT_FILENAMES["pdf"]

    json_path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown_report(normalized), encoding="utf-8")

    artifacts = {
        "json": _artifact_metadata(json_path, True),
        "markdown": _artifact_metadata(markdown_path, True),
    }

    for kind, path, writer in (
        ("docx", docx_path, _write_docx_report),
        ("pdf", pdf_path, _write_pdf_report),
    ):
        try:
            writer(normalized, path)
            artifacts[kind] = _artifact_metadata(path, True)
        except Exception as exc:
            artifacts[kind] = _artifact_metadata(path, False, error=str(exc))

    record = {
        "report_id": report_id,
        "report_name": normalized["metadata"]["report_name"],
        "room_name": normalized["metadata"]["room_name"],
        "overall_status": normalized["overall_status"],
        "checked_at": normalized["checked_at"],
        "saved_at": saved_at,
        "report_dir": str(report_dir),
        "artifacts": artifacts,
        "summary": dict(normalized["summary"]),
    }

    history = _load_index(root)
    history.insert(0, record)
    _save_index(root, history)
    return record


def list_reports(output_root) -> dict:
    items = _load_index(_reports_root(Path(output_root).resolve()))
    return {"items": items, "total": len(items)}


def get_report_record(output_root, report_id: str) -> dict:
    report_id = _normalize_text(report_id)
    for item in _load_index(_reports_root(Path(output_root).resolve())):
        if item.get("report_id") == report_id:
            return item
    raise FileNotFoundError(report_id)


def load_report(output_root, report_id: str) -> dict:
    record = get_report_record(output_root, report_id)
    json_path = Path(record["artifacts"]["json"]["path"])
    if not json_path.exists():
        raise FileNotFoundError(str(json_path))
    report = json.loads(json_path.read_text(encoding="utf-8-sig"))
    return {"record": record, "report": report}


def resolve_report_artifact(output_root, report_id: str, kind: str) -> tuple[Path, str]:
    normalized_kind = _normalize_text(kind).lower()
    if normalized_kind not in ARTIFACT_FILENAMES:
        raise ValueError(kind)
    record = get_report_record(output_root, report_id)
    artifact_key = "markdown" if normalized_kind == "md" else normalized_kind
    artifact = _normalize_dict(record.get("artifacts", {}).get(artifact_key))
    path = Path(_normalize_text(artifact.get("path")))
    if not path.exists():
        raise FileNotFoundError(str(path))
    return path, artifact_key


def delete_report(output_root, report_id: str) -> bool:
    root = _reports_root(Path(output_root).resolve())
    target_id = _normalize_text(report_id)
    history = _load_index(root)
    remaining = []
    deleted = False
    for item in history:
        if item.get("report_id") != target_id:
            remaining.append(item)
            continue
        report_dir = _resolve_report_dir(root, item)
        if report_dir.exists():
            shutil.rmtree(report_dir, ignore_errors=False)
        deleted = True
    if deleted:
        _save_index(root, remaining)
    return deleted


def cleanup_reports(output_root, *, retention_count=None, retention_days=None) -> dict:
    root = _reports_root(Path(output_root).resolve())
    history = sorted(
        _load_index(root),
        key=lambda item: _parse_iso_datetime(item.get("saved_at") or item.get("checked_at")),
        reverse=True,
    )
    now = datetime.now(UTC)
    keep_count = None if retention_count in (None, "") else max(0, int(retention_count))
    keep_days = None if retention_days in (None, "") else max(0, int(retention_days))
    cutoff = None if keep_days is None else now - timedelta(days=keep_days)

    retained = []
    removed = []
    for item in history:
        saved_at = _parse_iso_datetime(item.get("saved_at") or item.get("checked_at"))
        if cutoff is not None and saved_at < cutoff:
            removed.append(item)
            continue
        retained.append(item)

    if keep_count is not None and len(retained) > keep_count:
        removed.extend(retained[keep_count:])
        retained = retained[:keep_count]

    deleted = 0
    for item in removed:
        try:
            report_dir = _resolve_report_dir(root, item)
        except ValueError:
            continue
        if report_dir.exists():
            shutil.rmtree(report_dir, ignore_errors=False)
        deleted += 1

    _save_index(root, retained)
    return {
        "deleted": deleted,
        "remaining": len(retained),
        "retention_count": keep_count,
        "retention_days": keep_days,
    }
