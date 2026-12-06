"""
Helpers for keeping local test execution stable across Windows environments.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path


def _patch_opencv_unicode_paths() -> None:
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except Exception:
        return

    if getattr(cv2.imread, "__codex_unicode_safe__", False):
        return

    original_imread = cv2.imread
    original_imwrite = cv2.imwrite

    def imread_unicode_safe(filename, flags=cv2.IMREAD_COLOR):
        path = str(filename)
        image = original_imread(path, flags)
        if image is not None:
            return image
        try:
            buffer = np.fromfile(path, dtype=np.uint8)
        except Exception:
            return None
        if buffer.size == 0:
            return None
        return cv2.imdecode(buffer, flags)

    def imwrite_unicode_safe(filename, image, params=None):
        path = str(filename)
        ext = Path(path).suffix or ".png"
        encode_params = list(params or [])
        ok, encoded = cv2.imencode(ext, image, encode_params)
        if not ok:
            return False
        try:
            encoded.tofile(path)
            return True
        except Exception:
            return original_imwrite(path, image, encode_params)

    imread_unicode_safe.__codex_unicode_safe__ = True  # type: ignore[attr-defined]
    imwrite_unicode_safe.__codex_unicode_safe__ = True  # type: ignore[attr-defined]
    cv2.imread = imread_unicode_safe
    cv2.imwrite = imwrite_unicode_safe


def configure_test_temp_environment(project_root: str | Path) -> dict[str, Path]:
    root = Path(project_root).resolve()
    if any(ord(char) > 127 for char in str(root)):
        digest = hashlib.sha1(root.as_posix().encode("utf-8")).hexdigest()[:12]
        temp_root_base = Path(os.environ.get("CODEX_TEST_TEMP_BASE") or r"C:\codex_tmp")
        temp_root = temp_root_base / f"monitor_{digest}"
    else:
        temp_root = root / ".pytest_tmp"
    pytest_root = temp_root / "pytest"

    temp_root.mkdir(parents=True, exist_ok=True)
    pytest_root.mkdir(parents=True, exist_ok=True)

    os.environ["TMP"] = str(temp_root)
    os.environ["TEMP"] = str(temp_root)
    os.environ["PYTEST_DEBUG_TEMPROOT"] = str(pytest_root)
    tempfile.tempdir = str(temp_root)
    _patch_opencv_unicode_paths()

    return {
        "temp_root": temp_root,
        "pytest_root": pytest_root,
    }
