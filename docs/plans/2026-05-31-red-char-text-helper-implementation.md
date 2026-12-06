# Red Char Text Helper Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Refactor the red status/unit text OCR backends to share a common helper without changing external behavior.

**Architecture:** Keep the existing public backend names (`red_led_status_glyph_field_v1`, `red_led_unit_glyph_field_v1`) and current test expectations. Extract their repeated template-match pipeline into one internal helper that accepts mask strategy, trimming strategy, template set, and score threshold.

**Tech Stack:** Python, OpenCV, pytest, current OCR backend registry.

---

### Task 1: Lock current three-field behavior

**Files:**
- Test: `tests/test_digital_ocr_field_replay.py`

**Step 1: Run the existing 34ae replay test**

Run: `python -m pytest tests/test_digital_ocr_field_replay.py -q -k 34ae_red_char_window_sample_can_read_primary_value_with_sub_displays_when_available`

Expected: PASS

### Task 2: Extract the common helper

**Files:**
- Modify: `backend/core/digital_ocr.py`

**Step 1: Add an internal helper for red text glyph OCR**

The helper should:
- accept a preprocessed mask or mask builder
- apply caller-provided trimming logic
- normalize the glyph patch
- score against a caller-provided template set
- return a uniform OCR candidate dict

**Step 2: Rewire `red_led_status_glyph_field_v1` and `red_led_unit_glyph_field_v1`**

Keep backend names and thresholds unchanged.

### Task 3: Verify no regression

**Files:**
- Verify: `tests/test_digital_ocr_field_replay.py`
- Verify: `tests/test_digital_ocr_red_led_v2.py`
- Verify: `tests/test_meter_detector.py`

**Step 1: Run targeted regression**

Run: `python -m pytest tests/test_digital_ocr_field_replay.py tests/test_digital_ocr_red_led_v2.py tests/test_meter_detector.py -q -k "34ae or red_char_window or red_led_v2 or dark_lcd or sub_displays or three_new_real_samples or blue_white_lcd"`

Expected: PASS

