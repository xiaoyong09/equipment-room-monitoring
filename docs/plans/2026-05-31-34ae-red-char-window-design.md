# 34ae Red Char Window Design

## Goal

Support the real sample `34ae59ae-8cad-42c8-b5bb-200dcffe1473.png` by reading the primary value `61.9` without breaking the current digital OCR architecture.

## Problem Statement

The sample is not a single numeric field. It contains:

1. A left status glyph `A`
2. A middle primary numeric value `61.9`
3. A right unit glyph `C`/`℃`

The current `red_led_segment_field_v2` backend still misreads the cropped value window as `688`, `888`, or `8.88`. This means the remaining issue is not ROI cropping alone. The issue is that the current backend assumes seven-segment-like geometry, while this device uses a different red glowing character window style.

## Decision

Do not discard the current OCR architecture.

Keep:

- `sub_displays` as the structural solution
- `red_led_segment_field_v2` for standard red LED samples
- `dark_lcd_segment_field_v2` for the blue-white LCD samples

Add one targeted backend for this class of device:

- `red_led_char_window_field_v1`

## Scope

Phase 1 only solves the primary numeric value field inside the `34ae...` sample.

Out of scope for this phase:

- Generic OCR for arbitrary red glyph windows
- Reading the left status glyph
- Reading the right unit glyph
- Replacing the existing red LED backend

## Proposed Flow

1. Split the parent ROI with `sub_displays`
2. Mark the numeric middle field as `is_primary: true`
3. Route only that middle field to `red_led_char_window_field_v1`
4. Let the backend return `None` if the pattern is not confidently matched

## Backend Strategy

Use a lightweight template-oriented recognizer instead of more seven-segment heuristics.

The backend should:

1. Reuse the existing red mask preprocessing entry point
2. Work on the already cropped value window
3. Segment the window into three digits plus decimal placement
4. Compare each digit patch against narrow templates or normalized shape profiles
5. Return `61.9` for the real replay sample when the value window matches

This is a local extension, not a new default path.

## Acceptance Criteria

1. A replay test for `34ae...` fails before implementation and passes after implementation
2. `detect_meter_reading(..., sub_displays=[...])` returns the primary value `61.9`
3. Existing red LED and LCD replay tests still pass

