# ROI Overlay and List UI Design

## Overview
Add a minimal UI in Camera Detail to select ROI type, list ROIs, and render ROI overlays on the snapshot. The selector switches the active ROI list and drawing target (indicator vs meter). Names are auto-generated (ROI 1, ROI 2).

## Architecture
- Frontend only change in `frontend/src/views/CameraDetail.vue`.
- Use existing reactive ROI arrays: `indicatorRois`, `meterRois`.
- Replace `drawMode` with `roiType` to determine the active list.

## Components and Layout
- Snapshot box becomes a relative container with an absolute overlay layer.
- Overlay renders a rectangle per ROI in the active list.
- A new panel includes:
  - Type selector (indicator/meter).
  - ROI list table (name, x, y, w, h).
  - Delete per row.
  - Save button (placeholder).

## Data Flow
- `roiType` determines active list and drawing target.
- On mouse drag, new rect is pushed into the active list.
- List shows only active type.
- Delete removes by index from the active list.

## Error Handling
- If snapshot is missing, overlay is hidden.
- Existing snapshot load errors remain.

## Testing/Verification
- Manual: load snapshot, draw rectangles, verify overlay renders.
- Switch type selector, verify list and overlay update.
