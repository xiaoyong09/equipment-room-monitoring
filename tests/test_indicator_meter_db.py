import sys
from pathlib import Path

repo_root = Path(__file__).resolve().parents[1]
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

from backend.models.camera import Camera, CameraIndicator, CameraMeter
from backend.services.database import DatabaseService


def test_database_persists_indicator_meter(tmp_path):
    db_path = tmp_path / "test.db"
    db = DatabaseService(str(db_path))
    cam = Camera(id="1", name="t", ip="1.1.1.1")
    cam.indicators = [CameraIndicator(id="i1", name="L1", x=1, y=2, width=3, height=4)]
    cam.meters = [CameraMeter(id="m1", name="M1", x=5, y=6, width=7, height=8, meter_type="analog")]
    db.save_camera(cam)

    loaded = db.get_camera("1")
    assert loaded is not None
    assert loaded.indicators[0].name == "L1"
    assert loaded.meters[0].meter_type == "analog"
