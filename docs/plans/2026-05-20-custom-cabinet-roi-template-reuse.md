# Custom Cabinet ROI Template Reuse Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Let field operators save the currently tuned cabinet ROI set as a reusable custom template and apply it to another camera.

**Architecture:** Keep this as a frontend-only first slice. Store custom templates in browser localStorage with normalized ROI payloads and relative box ratios, then rebuild editable ROI drafts for the current camera size when applied.

**Tech Stack:** Vue 3, Element Plus, localStorage, existing ROI realtime helpers, Node test runner.

---

### Task 1: Custom Template Helper Tests

**Files:**
- Modify: `frontend/src/utils/roiRealtime.test.js`

**Steps:**
1. Add tests for building a custom template from indicator, meter, and switch ROI lists.
2. Add tests that applying a saved custom template scales ROI boxes to a new image size and assigns fresh IDs.
3. Add tests for localStorage load/save/delete behavior with invalid JSON tolerance.
4. Run `npm.cmd run test:unit -- src/utils/roiRealtime.test.js` and verify the new tests fail because helpers are missing.

### Task 2: Helper Implementation

**Files:**
- Modify: `frontend/src/utils/roiRealtime.js`

**Steps:**
1. Add a storage key constant for custom cabinet templates.
2. Implement `buildCustomCabinetRoiTemplate`.
3. Implement `buildCustomCabinetRoiTemplateDraft`.
4. Implement `loadCustomCabinetRoiTemplates`, `saveCustomCabinetRoiTemplate`, and `deleteCustomCabinetRoiTemplate`.
5. Re-run the focused unit test until green.

### Task 3: Camera Detail UI

**Files:**
- Modify: `frontend/src/views/CameraDetail.vue`

**Steps:**
1. Import the new helper functions.
2. Add local state for custom template name, selected template ID, and available templates.
3. Add buttons and a selector in the ROI toolbar: save current ROI template, apply custom template, delete custom template.
4. Reuse the existing template append logic so built-in and custom templates share one path.

### Task 4: Verification

**Commands:**
- `npm.cmd run test:unit -- src/utils/roiRealtime.test.js`
- `npm.cmd run build`
- Browser smoke on a temporary backend: create a camera, save/apply a template, and check console errors.

**Known Limits:** This first slice is browser-local. Cross-machine template sharing should be a later backend-backed enhancement.
