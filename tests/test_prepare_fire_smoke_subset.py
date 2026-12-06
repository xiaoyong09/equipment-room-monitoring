import json
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _write_file(path: Path, content: bytes | str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


def test_prepare_fire_smoke_subset_filters_labels_and_keeps_negatives(tmp_path):
    source = tmp_path / "source"
    _write_file(
        source / "data.yaml",
        "\n".join(
            [
                "train: ../train/images",
                "val: ../valid/images",
                "test: ../test/images",
                'names: ["other", "fire", "smoke"]',
            ]
        )
        + "\n",
    )

    for split_name in ("train", "valid", "test"):
        _write_file(source / split_name / "images" / f"{split_name}-fire.jpg", b"img")
        _write_file(source / split_name / "labels" / f"{split_name}-fire.txt", "1 0.5 0.5 0.2 0.2\n")
        _write_file(source / split_name / "images" / f"{split_name}-other.jpg", b"img")
        _write_file(source / split_name / "labels" / f"{split_name}-other.txt", "0 0.5 0.5 0.2 0.2\n")

    output = tmp_path / "output"
    result = subprocess.run(
        [
            sys.executable,
            "scripts/prepare_fire_smoke_subset.py",
            "--source",
            str(source),
            "--output",
            str(output),
            "--keep-negatives",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0, result.stderr
    body = json.loads(result.stdout)
    assert body["target_labels"] == ["fire", "smoke"]
    assert body["splits"]["train"]["exported_images"] == 2
    assert body["splits"]["train"]["negative_images"] == 1
    assert (output / "labels" / "train" / "train-other.txt").read_text(encoding="utf-8") == ""
    assert "names: [\"fire\", \"smoke\"]" in (output / "data.yaml").read_text(encoding="utf-8")


def test_prepare_fire_smoke_subset_can_drop_images_mixed_with_other_labels(tmp_path):
    source = tmp_path / "source"
    _write_file(
        source / "data.yaml",
        "\n".join(
            [
                "train: ../train/images",
                "val: ../valid/images",
                "test: ../test/images",
                'names: ["other", "fire", "smoke"]',
            ]
        )
        + "\n",
    )

    for split_name in ("train", "valid", "test"):
        _write_file(source / split_name / "images" / f"{split_name}-mixed.jpg", b"img")
        _write_file(
            source / split_name / "labels" / f"{split_name}-mixed.txt",
            "0 0.5 0.5 0.2 0.2\n1 0.5 0.5 0.3 0.3\n",
        )

    output = tmp_path / "output"
    result = subprocess.run(
        [
            sys.executable,
            "scripts/prepare_fire_smoke_subset.py",
            "--source",
            str(source),
            "--output",
            str(output),
            "--keep-negatives",
            "--drop-mixed-with-other",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0, result.stderr
    body = json.loads(result.stdout)
    assert body["splits"]["train"]["exported_images"] == 0
    assert body["splits"]["train"]["dropped_mixed_with_other"] == 1
