# Delivery Safety Hardening Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add guardrails so delivery restore/install workflows cannot accidentally write into a source checkout or Git metadata path.

**Architecture:** Add small path-validation helpers at the copy boundary, immediately before any restore/install target directory is created. Keep the checks local to backup restore and offline install code to avoid changing unrelated runtime behavior.

**Tech Stack:** Python 3.12, pytest, PowerShell, FastAPI project utilities.

---

### Task 1: Restore Guard

**Files:**
- Modify: `tests/test_operational_hardening.py`
- Modify: `backend/core/backup.py`

**Step 1: Write the failing test**

Add a test that creates a valid backup and tries to restore it into a fake source checkout containing `.git`, `backend`, `frontend`, `scripts`, `tests`, and `main.py`. Expect `ValueError` and no restored config file.

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_operational_hardening.py::test_restore_runtime_backup_rejects_source_checkout_target -q`

Expected: FAIL because `restore_runtime_backup` currently accepts the path.

**Step 3: Implement minimal guard**

Add helper functions in `backend/core/backup.py` to detect Git metadata paths, source checkout roots, and backup/restore path overlap. Call the guard before `restore_root.mkdir(...)`.

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_operational_hardening.py::test_restore_runtime_backup_rejects_source_checkout_target -q`

Expected: PASS.

### Task 2: Offline Install Guard

**Files:**
- Modify: `tests/test_release_bundle.py`
- Modify: `scripts/install_offline_release.ps1`
- Modify: `backend/core/distribution.py`

**Step 1: Write failing tests**

Add a PowerShell test that points `-TargetRoot` at a fake source checkout and expects an unsafe target error before Python is invoked. Also assert generated install scaffolds contain the guard.

**Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_release_bundle.py::test_install_offline_release_rejects_source_checkout_target tests/test_release_bundle.py::test_build_offline_release_bundle_creates_install_scaffold -q`

Expected: FAIL because the checked-in and generated scripts do not yet guard targets.

**Step 3: Implement script guard**

Add `Assert-SafeTargetRoot` helpers to the checked-in script and generated script text. Resolve the target once, validate it, use the resolved path for copy and `Set-Location`, and skip copying the target directory into itself.

**Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_release_bundle.py -q`

Expected: PASS.

### Task 3: Verification

Run:

```powershell
python -m pytest tests/test_operational_hardening.py tests/test_release_bundle.py -q
python -m pytest -q
cd frontend
npm run lint
npm run test:unit
npm run build
```

Expected: all commands exit 0.
