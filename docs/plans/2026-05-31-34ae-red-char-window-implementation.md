# 34ae Red Char Window Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Read the primary value `61.9` from the real sample `34ae59ae-8cad-42c8-b5bb-200dcffe1473.png` using a targeted red character window backend.

**Architecture:** Keep `sub_displays` as the top-level structure. Add a new opt-in backend `red_led_char_window_field_v1` for the middle numeric value window only. Do not replace existing backends.

**Tech Stack:** Python, OpenCV, pytest, existing `digital_ocr.py` backend registry.

---

### Task 1: Add the failing replay test

**Files:**
- Modify: `tests/test_digital_ocr_field_replay.py`

**Step 1: Write the failing test**

Add a replay test that uses `sub_displays` on `34ae59ae-8cad-42c8-b5bb-200dcffe1473.png` and expects the primary field value to be `61.9`.

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_digital_ocr_field_replay.py -q -k 34ae`

Expected: FAIL because the backend does not exist or does not return `61.9`.

### Task 2: Implement the minimal backend

**Files:**
- Modify: `backend/core/digital_ocr.py`

**Step 1: Add the backend**

Implement `red_led_char_window_field_v1` as a small template-oriented recognizer for the already cropped middle value field.

**Step 2: Register the backend**

Register it through `register_digital_ocr_backend(...)`.

**Step 3: Keep failure behavior safe**

Return `None` when the field does not match the expected pattern confidently.

### Task 3: Verify the new sample and guard regressions

**Files:**
- Modify: `tests/test_digital_ocr_field_replay.py`
- Verify: `tests/test_digital_ocr_red_led_v2.py`
- Verify: `tests/test_meter_detector.py`

**Step 1: Run the new replay test**

Run: `python -m pytest tests/test_digital_ocr_field_replay.py -q -k 34ae`

Expected: PASS

**Step 2: Run targeted regression**

Run: `python -m pytest tests/test_digital_ocr_field_replay.py tests/test_digital_ocr_red_led_v2.py tests/test_meter_detector.py -q -k "34ae or red_led_v2 or dark_lcd or sub_displays"`

Expected: PASS

