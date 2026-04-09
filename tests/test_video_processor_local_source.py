import numpy as np

from backend.core.video_processor import ProcessorConfig, VideoProcessor


def test_local_camera_scheme_resolves_to_device_index():
    processor = VideoProcessor(ProcessorConfig(camera_id="cam-local", stream_url="local://0"))

    assert processor._get_capture_source() == 0


def test_probe_stream_uses_local_camera_device_index(monkeypatch):
    opened_sources = []

    class FakeCapture:
        def __init__(self):
            self._opened = False

        def set(self, *_args):
            return True

        def open(self, source):
            opened_sources.append(source)
            self._opened = True
            return True

        def isOpened(self):
            return self._opened

        def read(self):
            return True, np.zeros((8, 8, 3), dtype=np.uint8)

        def release(self):
            self._opened = False

    monkeypatch.setattr("backend.core.video_processor.cv2.VideoCapture", FakeCapture)

    processor = VideoProcessor(ProcessorConfig(camera_id="cam-local", stream_url="local://0"))

    assert processor.probe_stream() is True
    assert opened_sources == [0]
