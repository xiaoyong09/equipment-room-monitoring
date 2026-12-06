# Phase 3 Alarm Closure Progress

## Completed In This Iteration

- Added a dedicated alarm evidence API: `/api/alarms/{alarm_id}/evidence`.
- Stored evidence items in the existing alarm workflow payload under `alarm.data.workflow.evidence`.
- Added audit-event recording for evidence capture through `alarm.add_evidence`.
- Extended alarm statistics with evidence metrics:
  - `evidence_total`
  - `alarms_with_evidence`
  - evidence counts by type
- Added the alarm detail UI evidence panel so operators can browse and append disposition evidence without leaving the alarm page.
- Added an SLA overview strip to the alarm list page for open, overdue, due-soon, and unassigned work.
- Added an SLA priority queue to the summary API:
  - `priority_total`
  - `priority_items`
  - `unassigned_items`
  - `workflow.sla_bucket` for `overdue`, `due_soon`, and `unassigned`
- Added alarm-list SLA views for all, priority queue, overdue, due-soon, and unassigned work so operators can triage by closure risk rather than only status.
- Added notification retry support:
  - `POST /api/alarms/{alarm_id}/notifications/{event_id}/retry`
  - retry count and last-attempt time update on the existing notification event row
  - failed notification rows now expose a retry action in alarm detail
- Added one-click escalation for overdue alarms:
  - `POST /api/alarms/{alarm_id}/escalate`
  - the route reassigns to the next configured dispatch contact when available
  - the alarm workflow and work order are updated together so detail and list views stay consistent
- Kept the implementation compatible with the current SQLite/PostgreSQL schema by avoiding a new table.
- Exported review and evidence counts into production release readiness so Phase 3 evidence becomes part of the formal release gate output.
- Added regression coverage for:
  - evidence storage on the service layer;
  - evidence API append behavior;
  - evidence statistics exposure.
  - SLA priority queue and unassigned queue exposure.
  - manual notification retry persistence and API behavior.
  - escalation endpoint reassignment and work-order sync.
  - notification delivery analytics helpers and UI exposure.

## Current Boundary

The closure workflow now has a standard place to retain disposition evidence, the alarm detail page can append evidence, and the list page can switch directly into SLA risk queues. Evidence is still stored in the alarm workflow JSON payload; a dedicated table should be considered only after evidence volume or filtering needs grow.

## Recommended Next Work

1. Add template-library metrics for note template usage and evidence attachment frequency.
2. Add evidence filtering once enough field records exist to justify a dedicated query model.
3. Add evidence filtering once enough field records exist to justify a dedicated query model.
4. Extend notification delivery analytics with per-contact failure rate and retry trend visibility if operators need deeper channel tracing.
