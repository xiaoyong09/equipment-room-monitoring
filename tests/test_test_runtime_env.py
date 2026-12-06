import os
import tempfile
from pathlib import Path

from backend.core.test_runtime import configure_test_temp_environment


def test_configure_test_temp_environment_sets_stable_project_local_paths(tmp_path, monkeypatch):
    monkeypatch.delenv("TMP", raising=False)
    monkeypatch.delenv("TEMP", raising=False)
    monkeypatch.delenv("PYTEST_DEBUG_TEMPROOT", raising=False)
    tempfile.tempdir = None

    paths = configure_test_temp_environment(tmp_path)

    expected_root = tmp_path / ".pytest_tmp"
    expected_pytest_root = expected_root / "pytest"

    assert paths["temp_root"] == expected_root
    assert paths["pytest_root"] == expected_pytest_root
    assert expected_root.exists()
    assert expected_pytest_root.exists()
    assert Path(os.environ["TMP"]) == expected_root
    assert Path(os.environ["TEMP"]) == expected_root
    assert Path(os.environ["PYTEST_DEBUG_TEMPROOT"]) == expected_pytest_root
    assert Path(tempfile.gettempdir()) == expected_root
