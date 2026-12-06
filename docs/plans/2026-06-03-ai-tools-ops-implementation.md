# AI Tools Ops UI Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add an operator-first `AI工具` area so field operators can review samples, export datasets, start visual training, switch pilot/production models, and roll back models without using the overloaded settings page.

**Architecture:** Reuse existing annotation and visual model registry capabilities, add one backend visual training API that wraps the existing `scripts/train_visual_model.py` workflow, and reorganize the frontend into three operator-facing pages under a new `AI工具` menu group. Keep the existing shell and monitoring pages intact while moving AI actions out of the settings page.

**Tech Stack:** Vue 3, Vue Router, Element Plus, Axios, FastAPI, existing Python services/scripts, pytest, existing frontend unit tests.

---

### Task 1: Add a backend visual training service

**Files:**
- Create: `backend/services/visual_training_service.py`
- Modify: `backend/services/__init__.py`
- Test: `tests/test_visual_training_service.py`

**Step 1: Write the failing test**

Create `tests/test_visual_training_service.py` with tests for:

- launching `scripts/train_visual_model.py` with dataset path, model name, stage, and optional training settings
- parsing successful JSON stdout payload
- surfacing subprocess failures as operator-friendly errors

Example test shape:

```python
def test_start_visual_training_runs_script_and_returns_payload(tmp_path, monkeypatch):
    service = VisualTrainingService(project_root=tmp_path, registry_root=tmp_path / "registry")

    def fake_run(command, **kwargs):
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=json.dumps({
                "model_name": "fire-smoke-pilot-v1",
                "stage": "pilot",
                "training_output_dir": str(tmp_path / "runs" / "fire-smoke-pilot-v1"),
            }),
            stderr="",
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = service.start_training(
        dataset_yaml=tmp_path / "dataset.yaml",
        model_name="fire-smoke-pilot-v1",
        stage="pilot",
    )
    assert result["model_name"] == "fire-smoke-pilot-v1"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_visual_training_service.py -v`

Expected: FAIL because `VisualTrainingService` does not exist yet.

**Step 3: Write minimal implementation**

Create `backend/services/visual_training_service.py` with:

- a `VisualTrainingService` class
- `start_training(...)` that calls `subprocess.run(...)`
- command assembly for `scripts/train_visual_model.py`
- JSON stdout parsing
- friendly `ValueError` for failed training or invalid output

Implementation notes:

- resolve script paths from `project_root`
- accept optional `epochs`, `imgsz`, `batch`, `device`, `workers`, `dry_run`
- do not add background task orchestration in this first pass

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_visual_training_service.py -v`

Expected: PASS

**Step 5: Commit**

```bash
git add backend/services/visual_training_service.py backend/services/__init__.py tests/test_visual_training_service.py
git commit -m "feat: add visual training service"
```

### Task 2: Add backend API endpoints for visual training

**Files:**
- Modify: `main.py`
- Modify: `backend/api/schemas.py`
- Test: `tests/test_visual_training_api.py`

**Step 1: Write the failing test**

Create `tests/test_visual_training_api.py` covering:

- `POST /api/system/visual-models/train` starts training and returns result payload
- payload validation rejects missing dataset or model name
- API returns friendly error if subprocess-backed training fails

Example test shape:

```python
def test_visual_training_endpoint_returns_training_result(client, monkeypatch):
    monkeypatch.setattr(main_module, "visual_training_service", FakeVisualTrainingService())
    response = client.post("/api/system/visual-models/train", json={
        "dataset_yaml": "C:/tmp/data.yaml",
        "model_name": "fire-smoke-pilot-v1",
        "stage": "pilot",
    })
    assert response.status_code == 200
    assert response.json()["model_name"] == "fire-smoke-pilot-v1"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_visual_training_api.py -v`

Expected: FAIL because the endpoint does not exist yet.

**Step 3: Write minimal implementation**

Add to `backend/api/schemas.py`:

- a request model such as `VisualModelTrainRequest`

Add to `main.py`:

- global `visual_training_service`
- startup initialization alongside existing services
- `POST /api/system/visual-models/train`

Return payload should include:

- `model_name`
- `stage`
- `labels`
- `training_output_dir`
- `model_path`
- `dataset`

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_visual_training_api.py -v`

Expected: PASS

**Step 5: Commit**

```bash
git add main.py backend/api/schemas.py tests/test_visual_training_api.py
git commit -m "feat: add visual training api"
```

### Task 3: Add frontend API helpers and model-training utility tests

**Files:**
- Modify: `frontend/src/utils/api.js`
- Modify: `frontend/src/api/index.js`
- Create: `frontend/src/utils/aiTools.js`
- Create: `frontend/src/utils/aiTools.test.js`
- Modify: `frontend/src/api/index.test.js`

**Step 1: Write the failing test**

Create `frontend/src/utils/aiTools.test.js` to cover:

- summary card mapping for AI workbench
- training form payload builder
- model action helper text for pilot/production/rollback

Update `frontend/src/api/index.test.js` to assert:

- `systemApi.trainVisualModel` exists

**Step 2: Run test to verify it fails**

Run: `npm test -- --runInBand frontend/src/api/index.test.js frontend/src/utils/aiTools.test.js`

Expected: FAIL because helper and API method do not exist yet.

**Step 3: Write minimal implementation**

In `frontend/src/utils/api.js`, add:

```js
trainVisualModel: (payload) => api.post('/system/visual-models/train', payload)
```

In `frontend/src/utils/aiTools.js`, add helpers for:

- workbench summary normalization
- training payload assembly
- action label text

Keep this file pure and view-agnostic for easy tests.

**Step 4: Run test to verify it passes**

Run: `npm test -- --runInBand frontend/src/api/index.test.js frontend/src/utils/aiTools.test.js`

Expected: PASS

**Step 5: Commit**

```bash
git add frontend/src/utils/api.js frontend/src/api/index.js frontend/src/api/index.test.js frontend/src/utils/aiTools.js frontend/src/utils/aiTools.test.js
git commit -m "feat: add ai tools frontend api helpers"
```

### Task 4: Add AI tools routes and restructure the shell menu

**Files:**
- Modify: `frontend/src/router/index.js`
- Modify: `frontend/src/App.vue`
- Test: `frontend/src/utils/waterAcceptanceRouteQuery.test.js`
- Create: `frontend/src/utils/aiToolsRoute.test.js`

**Step 1: Write the failing test**

Create `frontend/src/utils/aiToolsRoute.test.js` covering:

- AI tools route metadata
- menu order assumptions
- route names for:
  - `/ai-tools`
  - `/ai-tools/samples`
  - `/ai-tools/models`

**Step 2: Run test to verify it fails**

Run: `npm test -- --runInBand frontend/src/utils/aiToolsRoute.test.js`

Expected: FAIL because routes do not exist yet.

**Step 3: Write minimal implementation**

In `frontend/src/router/index.js`, add:

- `AIToolsWorkbench`
- `AISamplesAndData`
- `AITrainingAndModels`

Suggested paths:

- `/ai-tools`
- `/ai-tools/samples`
- `/ai-tools/models`

In `frontend/src/App.vue`, replace the single annotation entry and add grouped AI menu entries while keeping the existing shell layout.

Do not redesign the shell in this task.

**Step 4: Run test to verify it passes**

Run: `npm test -- --runInBand frontend/src/utils/aiToolsRoute.test.js`

Expected: PASS

**Step 5: Commit**

```bash
git add frontend/src/router/index.js frontend/src/App.vue frontend/src/utils/aiToolsRoute.test.js
git commit -m "feat: add ai tools navigation"
```

### Task 5: Build the AI workbench page

**Files:**
- Create: `frontend/src/views/AIToolsWorkbench.vue`
- Create: `frontend/src/utils/aiWorkbench.js`
- Create: `frontend/src/utils/aiWorkbench.test.js`

**Step 1: Write the failing test**

Create `frontend/src/utils/aiWorkbench.test.js` to verify:

- workbench cards show pending review count, latest training state, pilot model, production model
- CTA cards build correct destination routes
- empty-state copy remains operator-friendly

**Step 2: Run test to verify it fails**

Run: `npm test -- --runInBand frontend/src/utils/aiWorkbench.test.js`

Expected: FAIL because helper module does not exist yet.

**Step 3: Write minimal implementation**

Create `frontend/src/views/AIToolsWorkbench.vue` with:

- status cards
- recent activity list
- three primary CTAs:
  - `去复核样本`
  - `发起训练`
  - `切换模型`

Use existing APIs:

- `annotationApi.getProjects()`
- `annotationApi.getItems(...)`
- `systemApi.getVisualModels()`

Keep styling consistent with existing card layout in `frontend/src/styles/main.scss`.

**Step 4: Run test to verify it passes**

Run: `npm test -- --runInBand frontend/src/utils/aiWorkbench.test.js`

Expected: PASS

**Step 5: Commit**

```bash
git add frontend/src/views/AIToolsWorkbench.vue frontend/src/utils/aiWorkbench.js frontend/src/utils/aiWorkbench.test.js
git commit -m "feat: add ai tools workbench"
```

### Task 6: Refactor annotation workspace into Samples and Data

**Files:**
- Create: `frontend/src/views/AISamplesAndData.vue`
- Modify: `frontend/src/views/AnnotationWorkspace.vue`
- Modify: `frontend/src/stores/annotation.js`
- Modify: `frontend/src/utils/annotationWorkspace.js`
- Modify: `frontend/src/utils/annotationWorkspace.test.js`

**Step 1: Write the failing test**

Extend `frontend/src/utils/annotationWorkspace.test.js` to cover:

- operator-facing export success summary
- project progress summary
- route handoff from export to training

**Step 2: Run test to verify it fails**

Run: `npm test -- --runInBand frontend/src/utils/annotationWorkspace.test.js`

Expected: FAIL because progress summary and training handoff helpers do not exist yet.

**Step 3: Write minimal implementation**

Refactor so `AISamplesAndData.vue` becomes the operator page while `AnnotationWorkspace.vue` can either:

- become a thin wrapper, or
- remain as the underlying implementation imported into the new page

Add operator-friendly elements:

- project progress summary
- clearer status wording
- `导出后去训练` button that routes to `/ai-tools/models`

Do not over-engineer draw tooling in this task.

**Step 4: Run test to verify it passes**

Run: `npm test -- --runInBand frontend/src/utils/annotationWorkspace.test.js`

Expected: PASS

**Step 5: Commit**

```bash
git add frontend/src/views/AISamplesAndData.vue frontend/src/views/AnnotationWorkspace.vue frontend/src/stores/annotation.js frontend/src/utils/annotationWorkspace.js frontend/src/utils/annotationWorkspace.test.js
git commit -m "feat: add ai samples and data page"
```

### Task 7: Build the Training and Models page

**Files:**
- Create: `frontend/src/views/AITrainingAndModels.vue`
- Create: `frontend/src/utils/aiTrainingModels.js`
- Create: `frontend/src/utils/aiTrainingModels.test.js`
- Modify: `frontend/src/utils/modelRegistry.js`
- Modify: `frontend/src/utils/modelRegistry.test.js`

**Step 1: Write the failing test**

Create `frontend/src/utils/aiTrainingModels.test.js` covering:

- training form defaults
- pilot/production model action visibility
- confirmation copy helper for:
  - training
  - production switch
  - rollback

Extend `frontend/src/utils/modelRegistry.test.js` to verify operator-facing display helpers.

**Step 2: Run test to verify it fails**

Run: `npm test -- --runInBand frontend/src/utils/aiTrainingModels.test.js frontend/src/utils/modelRegistry.test.js`

Expected: FAIL because training page helpers do not exist yet.

**Step 3: Write minimal implementation**

Create `frontend/src/views/AITrainingAndModels.vue` with sections for:

- current pilot/production model
- training form
- training result summary
- registered model cards
- actions:
  - `开始训练`
  - `切换为试点模型`
  - `切换为正式模型`
  - `回滚上一模型`

Use confirm dialogs for:

- training start
- production activation
- rollback

Hide low-level path fields behind a collapsible advanced section.

**Step 4: Run test to verify it passes**

Run: `npm test -- --runInBand frontend/src/utils/aiTrainingModels.test.js frontend/src/utils/modelRegistry.test.js`

Expected: PASS

**Step 5: Commit**

```bash
git add frontend/src/views/AITrainingAndModels.vue frontend/src/utils/aiTrainingModels.js frontend/src/utils/aiTrainingModels.test.js frontend/src/utils/modelRegistry.js frontend/src/utils/modelRegistry.test.js
git commit -m "feat: add ai training and model management page"
```

### Task 8: Slim down the Settings page and preserve advanced controls

**Files:**
- Modify: `frontend/src/views/Settings.vue`
- Test: `frontend/src/utils/modelRegistry.test.js`

**Step 1: Write the failing test**

Add or extend tests for helper copy indicating that:

- primary AI actions moved out of settings
- advanced AI configuration remains available

**Step 2: Run test to verify it fails**

Run: `npm test -- --runInBand frontend/src/utils/modelRegistry.test.js`

Expected: FAIL because helper copy does not reflect the new page structure.

**Step 3: Write minimal implementation**

In `frontend/src/views/Settings.vue`:

- remove the large operator-facing visual model action block
- keep advanced AI config such as base model path, GPU, intervals
- add a small pointer card or banner linking to:
  - `/ai-tools`
  - `/ai-tools/samples`
  - `/ai-tools/models`

This task is about de-duplication, not feature removal.

**Step 4: Run test to verify it passes**

Run: `npm test -- --runInBand frontend/src/utils/modelRegistry.test.js`

Expected: PASS

**Step 5: Commit**

```bash
git add frontend/src/views/Settings.vue frontend/src/utils/modelRegistry.test.js
git commit -m "refactor: move primary ai actions out of settings"
```

### Task 9: Add end-to-end regression coverage for the new operator flow

**Files:**
- Modify: `tests/test_browser_smoke_core_pages.py`
- Create: `tests/test_visual_training_api.py` if not already created in Task 2
- Modify: `scripts/browser_smoke_core_pages.py`

**Step 1: Write the failing test**

Add smoke coverage for:

- AI tools menu visibility
- AI workbench page load
- Samples and Data page load
- Training and Models page load

If browser smoke cannot complete real training, verify presence of form and action buttons instead of triggering long training.

**Step 2: Run test to verify it fails**

Run: `pytest tests/test_browser_smoke_core_pages.py -v`

Expected: FAIL because AI tools routes are not included in the smoke path yet.

**Step 3: Write minimal implementation**

Update smoke scripts to visit new pages and assert key strings:

- `AI工作台`
- `样本与数据`
- `训练与模型`

**Step 4: Run test to verify it passes**

Run: `pytest tests/test_browser_smoke_core_pages.py -v`

Expected: PASS

**Step 5: Commit**

```bash
git add tests/test_browser_smoke_core_pages.py scripts/browser_smoke_core_pages.py
git commit -m "test: cover ai tools operator flow"
```

### Task 10: Full verification and cleanup

**Files:**
- Modify: any touched files from Tasks 1-9 as needed

**Step 1: Run targeted backend tests**

Run:

```bash
pytest tests/test_visual_training_service.py tests/test_visual_training_api.py tests/test_visual_model_registry.py -v
```

Expected: PASS

**Step 2: Run targeted frontend tests**

Run:

```bash
npm test -- --runInBand frontend/src/api/index.test.js frontend/src/utils/aiTools.test.js frontend/src/utils/aiWorkbench.test.js frontend/src/utils/annotationWorkspace.test.js frontend/src/utils/aiTrainingModels.test.js frontend/src/utils/modelRegistry.test.js
```

Expected: PASS

**Step 3: Run browser smoke**

Run:

```bash
pytest tests/test_browser_smoke_core_pages.py -v
```

Expected: PASS

**Step 4: Do a manual sanity pass**

Checklist:

- menu order looks correct
- AI tools pages are reachable
- training form has confirm dialog
- production switch has confirm dialog
- rollback has confirm dialog
- settings page no longer duplicates operator actions

**Step 5: Commit final cleanup**

```bash
git add frontend/src backend tests scripts
git commit -m "feat: add operator-focused ai tools workflow"
```
