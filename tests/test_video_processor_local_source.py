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


def test_capture_snapshot_prefers_latest_frame_without_reading_live_capture():
    class FakeCapture:
        def __init__(self):
            self.read_calls = 0

        def isOpened(self):
            return True

        def read(self):
            self.read_calls += 1
            return False, None

    processor = VideoProcessor(ProcessorConfig(camera_id="cam-latest", stream_url="rtsp://example/live"))
    processor._capture = FakeCapture()
    processor._latest_frame = np.full((6, 6, 3), 128, dtype=np.uint8)

    snapshot = processor.capture_snapshot()

    assert snapshot
    assert processor._capture.read_calls == 0


def test_capture_loop_reopens_network_stream_after_repeated_read_failures(monkeypatch):
    captures = []
    frame = np.zeros((8, 8, 3), dtype=np.uint8)

    class FakeCapture:
        def __init__(self, source):
            self.source = source
            self.opened = True
            self.read_calls = 0
            self.released = False
            captures.append(self)

        def isOpened(self):
            return self.opened

        def read(self):
            self.read_calls += 1
            if len(captures) == 1:
                if self.read_calls >= 4:
                    processor.running = False
                return False, None
            return True, frame

        def release(self):
            self.opened = False
            self.released = True

    monkeypatch.setattr("backend.core.video_processor.cv2.VideoCapture", lambda source: FakeCapture(source))
    monkeypatch.setattr("backend.core.video_processor.time.sleep", lambda *_args: None)

    processor = VideoProcessor(ProcessorConfig(camera_id="cam-rtsp", stream_url="rtsp://example/live"))
    processor.process_frame = lambda _frame: setattr(processor, "running", False)
    processor.running = True

    processor._capture_loop()

    assert len(captures) >= 2
    assert captures[0].released is True
    assert processor._stats["frames_read"] == 1
