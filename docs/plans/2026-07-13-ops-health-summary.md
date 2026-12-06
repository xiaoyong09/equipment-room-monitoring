# Operations Health Summary

## Scope

Added a single operations health summary entry point for post-Phase-5 delivery and routine site checks.

## Deliverables

- `scripts/summarize_ops_health.py`
  - Reads the latest release regression, production readiness, field resource closure, field enhanced acceptance, PostgreSQL cutover drill, and PostgreSQL runtime smoke reports.
  - Writes:
    - `logs/ops-health-summary/ops-health-summary-<timestamp>.json`
    - `logs/ops-health-summary/ops-health-summary-<timestamp>.md`
    - `logs/ops-health-summary/ops-health-summary-latest.json`
    - `logs/ops-health-summary/ops-health-summary-latest.md`
- `tests/test_ops_health_summary_script.py`
  - Covers all-pass summary, missing critical evidence, and report persistence.
- `GET /api/system/ops-health/summary`
  - Refreshes and returns the same summary payload used by the command-line report.
- System Health page
  - Adds a compact operations overview panel for release regression, production readiness, field closure, enhanced acceptance, PostgreSQL cutover drill, and PostgreSQL runtime smoke.
- Release bundles now include `scripts/summarize_ops_health.py`.
- The release regression default Python suite now includes the ops health summary tests.

## Current Result

The current workspace summary is ready:

- `ready=true`
- `pass=6`
- `fail=0`
- `missing=0`
- `warn=0`

The six summarized components are:

- Release regression
- Production release readiness
- Field resource closure
- Field enhanced acceptance
- PostgreSQL cutover drill
- PostgreSQL runtime smoke

## Next Step

Expose `ops-health-summary-latest.json` through a backend endpoint and add a compact System Health panel so operators can inspect the same gate state from the UI.

Completed on 2026-07-13:

- Backend endpoint added.
- Frontend System Health panel added.
- API and frontend utility tests added.

Next: add a one-click "refresh full evidence" action that runs release regression or a lighter site-check profile from the UI with clear timeout and permission controls.
