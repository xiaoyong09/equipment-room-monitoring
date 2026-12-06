import base64

from backend.services.camera_service import CameraService


class _Project:
    id = "project-1"


class _AnnotationService:
    def __init__(self):
        self.items = []

    def get_or_create_active_learning_project(self):
        return _Project()

    def enqueue_item(self, **kwargs):
        self.items.append(kwargs)


def test_difficult_roi_samples_are_queued_once_per_reason():
    service = CameraService.__new__(CameraService)
    service.annotation_service = _AnnotationService()
    service._difficult_sample_last_seen = {}
    service.capture_snapshot = lambda camera_id: base64.b64encode(b"image").decode("ascii")
    results = [{"roi_id": "lamp-1", "quality_status": "quality_bad", "state": "unknown"}]

    service._queue_difficult_roi_samples("camera-1", results)
    service._queue_difficult_roi_samples("camera-1", results)

    assert len(service.annotation_service.items) == 1
    item = service.annotation_service.items[0]
    assert item["project_id"] == "project-1"
    assert item["source_type"] == "difficult_roi_candidate"
    assert item["image_bytes"] == b"image"
