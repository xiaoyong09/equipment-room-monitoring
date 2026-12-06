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


def _make_dataset(root: Path, train_payloads: list[str], val_payloads: list[str], test_payloads: list[str]) -> None:
    _write_file(
        root / "data.yaml",
        "\n".join(
            [
                f"path: {root.as_posix()}",
                "train: images/train",
                "val: images/val",
                "test: images/test",
                'names: ["fire", "smoke"]',
            ]
        )
        + "\n",
    )
    for split, payloads in {"train": train_payloads, "val": val_payloads, "test": test_payloads}.items():
        for index, payload in enumerate(payloads, start=1):
            _write_file(root / "images" / split / f"{split}-{index}.jpg", b"img")
            _write_file(root / "labels" / split / f"{split}-{index}.txt", payload)


def test_build_fire_smoke_hybrid_dataset_augments_train_only(tmp_path):
    primary = tmp_path / "primary"
    supplemental = tmp_path / "supp"
    _make_dataset(
        primary,
        ["0 0.5 0.5 0.2 0.2\n", "1 0.4 0.4 0.1 0.1\n"],
        ["0 0.5 0.5 0.2 0.2\n"],
        ["1 0.5 0.5 0.2 0.2\n"],
    )
    _make_dataset(
        supplemental,
        ["0 0.5 0.5 0.2 0.2\n", "0 0.5 0.5 0.3 0.3\n", "", "", ""],
        ["0 0.5 0.5 0.2 0.2\n"],
        ["0 0.5 0.5 0.2 0.2\n"],
    )

    output = tmp_path / "hybrid"
    result = subprocess.run(
        [
            sys.executable,
            "scripts/build_fire_smoke_hybrid_dataset.py",
            "--primary",
            str(primary),
            "--supplemental",
            str(supplemental),
            "--output",
            str(output),
            "--negative-ratio",
            "1",
            "--seed",
            "7",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0, result.stderr
    body = json.loads(result.stdout)
    assert body["splits"]["train"]["primary_images"] == 2
    assert body["splits"]["train"]["supplemental_positive_images"] == 2
    assert body["splits"]["train"]["supplemental_negative_images"] == 2
    assert body["splits"]["train"]["total_images"] == 6
    assert body["splits"]["val"]["total_images"] == 1
    assert body["splits"]["test"]["total_images"] == 1
    assert body["splits"]["train"]["box_counts"] == {"fire": 3, "smoke": 1}
    assert len(list((output / "images" / "train").glob("*.jpg"))) == 6
    assert len(list((output / "images" / "val").glob("*.jpg"))) == 1
    assert len(list((output / "images" / "test").glob("*.jpg"))) == 1


def test_build_fire_smoke_hybrid_dataset_respects_positive_and_negative_caps(tmp_path):
    primary = tmp_path / "primary"
    supplemental = tmp_path / "supp"
    _make_dataset(primary, ["0 0.5 0.5 0.2 0.2\n"], ["1 0.5 0.5 0.2 0.2\n"], ["0 0.5 0.5 0.2 0.2\n"])
    _make_dataset(
        supplemental,
        ["0 0.5 0.5 0.2 0.2\n", "0 0.5 0.5 0.2 0.2\n", "", "", ""],
        ["0 0.5 0.5 0.2 0.2\n"],
        ["0 0.5 0.5 0.2 0.2\n"],
    )

    output = tmp_path / "hybrid"
    result = subprocess.run(
        [
            sys.executable,
            "scripts/build_fire_smoke_hybrid_dataset.py",
            "--primary",
            str(primary),
            "--supplemental",
            str(supplemental),
            "--output",
            str(output),
            "--max-supplemental-positives",
            "1",
            "--negative-ratio",
            "5",
            "--max-supplemental-negatives",
            "1",
            "--seed",
            "11",
        ],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0, result.stderr
    body = json.loads(result.stdout)
    assert body["splits"]["train"]["supplemental_positive_images"] == 1
    assert body["splits"]["train"]["supplemental_negative_images"] == 1
    assert body["splits"]["train"]["total_images"] == 3
