from pathlib import Path


def test_visual_model_registry_can_register_and_activate_models(tmp_path):
    from backend.models.model_registry import (
        load_visual_model_registry,
        register_visual_model,
        set_active_visual_model,
    )

    registry_root = tmp_path / "registry"
    model_a = tmp_path / "models" / "fire-smoke-v1.pt"
    model_b = tmp_path / "models" / "fire-smoke-v2.pt"
    metrics_b = tmp_path / "metrics" / "fire-smoke-v2.json"
    model_a.parent.mkdir(parents=True)
    metrics_b.parent.mkdir(parents=True)
    model_a.write_bytes(b"model-a")
    model_b.write_bytes(b"model-b")
    metrics_b.write_text('{"mAP50": 0.81}', encoding="utf-8")

    register_visual_model(
        registry_root=registry_root,
        model_name="fire-smoke-v1",
        model_path=model_a,
        labels=["fire", "smoke"],
        metrics_path=None,
        source_dataset_path="C:/datasets/fire-smoke-v1/data.yaml",
    )
    register_visual_model(
        registry_root=registry_root,
        model_name="fire-smoke-v2",
        model_path=model_b,
        labels=["fire", "smoke"],
        metrics_path=metrics_b,
        source_dataset_path="C:/datasets/fire-smoke-v2/data.yaml",
    )
    set_active_visual_model(registry_root=registry_root, model_name="fire-smoke-v2")

    registry = load_visual_model_registry(registry_root)

    assert registry["active_model"] == "fire-smoke-v2"
    assert len(registry["models"]) == 2
    assert registry["models"]["fire-smoke-v2"]["model_path"] == str(model_b)
    assert registry["models"]["fire-smoke-v2"]["metrics_path"] == str(metrics_b)

