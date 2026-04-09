# Site Acceptance Automation Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add a site acceptance automation workflow that validates the installable deployment, records results, and reduces manual field steps.

**Architecture:** Implement a Python acceptance runner for HTTP/auth/report logic and a PowerShell orchestrator for field execution, optional WinSW validation, optional restore smoke checks, and WebSocket probing. Keep manual-only items explicit in the generated report.

**Tech Stack:** Python 3.12, httpx, PowerShell, FastAPI, pytest

---

### Task 1: Acceptance runner tests

**Files:**
- Create: `tests/test_site_acceptance.py`
- Modify: `tests/conftest.py`

**Step 1: Write the failing test**

Add tests for:
- health + ready + docs + root checks
- auth login + protected API checks
- markdown/json report generation with manual follow-up items

**Step 2: Run test to verify it fails**

Run:
```powershell
pytest tests/test_site_acceptance.py -q
```

**Step 3: Write minimal implementation**

Implement only the Python acceptance runner needed for the tests.

**Step 4: Run test to verify it passes**

Run:
```powershell
pytest tests/test_site_acceptance.py -q
```

**Step 5: Commit**

Do not commit yet in this session.

### Task 2: PowerShell orchestration

**Files:**
- Create: `scripts/run_site_acceptance.ps1`
- Create: `scripts/site_acceptance.py`

**Step 1: Add the Python CLI**

Support:
- base URL
- username/password
- output directory
- markdown/json report output

**Step 2: Add the PowerShell wrapper**

Support:
- preflight
- Python runner
- WebSocket ping
- optional WinSW validation
- optional restore smoke validation

**Step 3: Run targeted verification**

Run:
```powershell
pytest tests/test_site_acceptance.py -q
```

### Task 3: Field docs

**Files:**
- Modify: `docs/现场验收最短清单.md`
- Add: `docs/site-acceptance-report-format.md`
- Modify: `README.md`

**Step 1: Update the shortest checklist**

Replace manual command sprawl with the new acceptance script as the default path.

**Step 2: Document the report**

Describe automatic pass/fail/manual-pending semantics.

**Step 3: Verify**

Run:
```powershell
python .\scripts\preflight_check.py
```

### Task 4: End-to-end execution

**Files:**
- No new files expected

**Step 1: Run the new acceptance automation locally**

Use a started local backend or a temporary process.

**Step 2: Run full suite**

Run:
```powershell
pytest -q
```
