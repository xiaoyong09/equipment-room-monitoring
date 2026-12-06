from pathlib import Path

import main


def test_audio_source_api_crud_baseline_probe_and_score(client, monkeypatch):
    camera_response = client.post(
        "/api/cameras",
        json={
            "name": "声纹联动摄像头",
            "ip": "192.0.2.90",
            "room": "配电房",
            "rtsp_url": "rtsp://192.0.2.90/live",
        },
    )
    assert camera_response.status_code == 200
    camera_id = camera_response.json()["id"]

    create_response = client.post(
        "/api/audio-sources",
        json={
            "name": "配电柜声纹点",
            "source_kind": "ipc_audio",
            "stream_url": "rtsp://192.0.2.90/audio",
            "room": "配电房",
            "location": "1号柜",
            "linked_camera_id": camera_id,
        },
    )
    assert create_response.status_code == 200
    source_id = create_response.json()["id"]

    list_response = client.get("/api/audio-sources", params={"room": "配电房"})
    assert list_response.status_code == 200
    assert [item["id"] for item in list_response.json()] == [source_id]

    update_response = client.put(
        f"/api/audio-sources/{source_id}",
        json={"location": "1号柜左侧", "consecutive_seconds": 2.0},
    )
    assert update_response.status_code == 200
    assert update_response.json()["location"] == "1号柜左侧"

    probe_response = client.post(f"/api/audio-sources/{source_id}/test-stream")
    assert probe_response.status_code == 200
    assert probe_response.json()["status"] == "configured"

    capture_calls = []

    def fake_capture_baseline(captured_source_id, **kwargs):
        capture_calls.append({"source_id": captured_source_id, **kwargs})
        source = main.audio_source_service.get_audio_source(captured_source_id)
        source.baseline_status = "ready"
        source.baseline_profile = {"status": "ready", "sample_count": 3, "feature_keys": ["rms"]}
        source.warning_threshold = 2.0
        source.critical_threshold = 4.0
        main.audio_source_service.db.save_audio_source(source)
        return source.baseline_profile

    monkeypatch.setattr(main.audio_source_service, "capture_baseline_profile", fake_capture_baseline)

    capture_response = client.post(
        f"/api/audio-sources/{source_id}/baseline-capture",
        json={
            "duration_seconds": 4,
            "window_seconds": 1.0,
            "threshold_sigma": 2.0,
            "timeout_seconds": 9,
            "confirmed_normal": True,
            "enforce_field_coverage": False,
            "operating_condition": "day",
            "coverage_tags": ["day", "no_load"],
        },
    )
    assert capture_response.status_code == 200
    assert capture_response.json()["baseline_status"] == "ready"
    assert capture_calls[0]["source_id"] == source_id
    assert capture_calls[0]["duration_seconds"] == 4
    assert capture_calls[0]["timeout_seconds"] == 9
    assert capture_calls[0]["operating_condition"] == "day"
    assert capture_calls[0]["coverage_tags"] == ["day", "no_load"]

    baseline_response = client.post(
        f"/api/audio-sources/{source_id}/baseline-profile",
        json={
            "threshold_sigma": 2.0,
            "confirmed_normal": True,
            "enforce_field_coverage": False,
            "features": [
                {"rms": 0.20, "peak": 0.40, "zero_crossing_rate": 0.05, "high_band_ratio": 0.10},
                {"rms": 0.21, "peak": 0.41, "zero_crossing_rate": 0.052, "high_band_ratio": 0.11},
                {"rms": 0.19, "peak": 0.39, "zero_crossing_rate": 0.048, "high_band_ratio": 0.09},
                {"rms": 0.205, "peak": 0.405, "zero_crossing_rate": 0.051, "high_band_ratio": 0.105},
            ],
        },
    )
    assert baseline_response.status_code == 200
    assert baseline_response.json()["baseline_status"] == "ready"

    score_response = client.post(
        f"/api/audio-sources/{source_id}/score",
        json={
            "features": {"rms": 0.45, "peak": 0.90, "zero_crossing_rate": 0.20, "high_band_ratio": 0.55}
        },
    )
    assert score_response.status_code == 200
    assert score_response.json()["severity"] == "critical"
    assert score_response.json()["alarm_created"] is True

    delete_response = client.delete(f"/api/audio-sources/{source_id}")
    assert delete_response.status_code == 200
    assert main.audio_source_service.get_audio_source(source_id) is None


def test_audio_source_api_probe_reuses_linked_camera_stream_when_audio_url_missing(client):
    camera_response = client.post(
        "/api/cameras",
        json={
            "name": "联动摄像头",
            "ip": "192.0.2.190",
            "room": "配电房",
            "rtsp_url": "rtsp://192.0.2.190/Streaming/Channels/101",
        },
    )
    assert camera_response.status_code == 200
    camera_id = camera_response.json()["id"]

    create_response = client.post(
        "/api/audio-sources",
        json={
            "name": "未单填流地址声纹点",
            "source_kind": "ipc_audio",
            "stream_url": "",
            "linked_camera_id": camera_id,
        },
    )
    assert create_response.status_code == 200
    source_id = create_response.json()["id"]

    probe_response = client.post(f"/api/audio-sources/{source_id}/test-stream")

    assert probe_response.status_code == 200
    payload = probe_response.json()
    assert payload["status"] == "configured"
    assert payload["stream_url"] == "rtsp://192.0.2.190/Streaming/Channels/101"
    assert payload["resolved_stream_url"] == "rtsp://192.0.2.190/Streaming/Channels/101"
    assert payload["stream_resolution"]["source"] == "linked_camera_main"


def test_audio_source_api_probe_returns_attempted_stream_diagnostics(client, monkeypatch):
    camera_response = client.post(
        "/api/cameras",
        json={
            "name": "多候选联动摄像头",
            "ip": "192.0.2.192",
            "room": "配电房",
            "rtsp_url": "rtsp://192.0.2.192/Streaming/Channels/101",
        },
    )
    assert camera_response.status_code == 200
    camera_id = camera_response.json()["id"]

    create_response = client.post(
        "/api/audio-sources",
        json={
            "name": "多候选音频点位",
            "source_kind": "ipc_audio",
            "stream_url": "",
            "linked_camera_id": camera_id,
        },
    )
    assert create_response.status_code == 200
    source_id = create_response.json()["id"]

    def fake_test_stream(captured_source_id, **kwargs):
        assert captured_source_id == source_id
        return {
            "status": "ok",
            "executed": True,
            "resolved_stream_url": "rtsp://192.0.2.192/Streaming/Channels/102",
            "stream_resolution": {
                "source": "linked_camera_sub",
                "linked_camera_id": camera_id,
                "linked_camera_name": "多候选联动摄像头",
                "attempted_sources": ["linked_camera_main", "linked_camera_sub"],
            },
            "attempted_streams": [
                {
                    "source": "linked_camera_main",
                    "stream_url": "rtsp://192.0.2.192/Streaming/Channels/101",
                    "diagnosis_code": "no_audio_stream",
                    "status": "error",
                },
                {
                    "source": "linked_camera_sub",
                    "stream_url": "rtsp://192.0.2.192/Streaming/Channels/102",
                    "diagnosis_code": "audio_signal_detected",
                    "status": "ok",
                },
            ],
            "diagnosis_code": "audio_signal_detected",
            "diagnosis_summary": "已自动从联动摄像头子码流拿到有效音频样本。",
            "recommendations": ["主码流无音轨，已自动切换到子码流。"],
        }

    monkeypatch.setattr(main.audio_source_service, "test_stream", fake_test_stream)

    probe_response = client.post(
        f"/api/audio-sources/{source_id}/test-stream",
        json={"execute": True, "timeout_seconds": 8},
    )

    assert probe_response.status_code == 200
    payload = probe_response.json()
    assert payload["resolved_stream_url"] == "rtsp://192.0.2.192/Streaming/Channels/102"
    assert payload["stream_resolution"]["source"] == "linked_camera_sub"
    assert payload["stream_resolution"]["attempted_sources"] == ["linked_camera_main", "linked_camera_sub"]
    assert payload["attempted_streams"][0]["diagnosis_code"] == "no_audio_stream"
    assert payload["attempted_streams"][1]["diagnosis_code"] == "audio_signal_detected"


def test_audio_source_api_capture_baseline_reuses_linked_camera_stream_when_audio_url_missing(client, monkeypatch):
    camera_response = client.post(
        "/api/cameras",
        json={
            "name": "基线联动摄像头",
            "ip": "192.0.2.191",
            "room": "配电房",
            "rtsp_url": "rtsp://192.0.2.191/Streaming/Channels/101",
        },
    )
    assert camera_response.status_code == 200
    camera_id = camera_response.json()["id"]

    create_response = client.post(
        "/api/audio-sources",
        json={
            "name": "复用摄像头采集基线",
            "source_kind": "ipc_audio",
            "stream_url": "",
            "linked_camera_id": camera_id,
        },
    )
    assert create_response.status_code == 200
    source_id = create_response.json()["id"]
    capture_calls = []

    def fake_capture_baseline(captured_source_id, **kwargs):
        capture_calls.append({"source_id": captured_source_id, **kwargs})
        source = main.audio_source_service.get_audio_source(captured_source_id)
        source.baseline_status = "ready"
        source.baseline_profile = {"status": "ready", "sample_count": 3, "feature_keys": ["rms"]}
        source.warning_threshold = 2.0
        source.critical_threshold = 4.0
        main.audio_source_service.db.save_audio_source(source)
        return source.baseline_profile

    monkeypatch.setattr(main.audio_source_service, "capture_baseline_profile", fake_capture_baseline)

    capture_response = client.post(
        f"/api/audio-sources/{source_id}/baseline-capture",
        json={"duration_seconds": 4},
    )

    assert capture_response.status_code == 200
    assert capture_response.json()["baseline_status"] == "ready"
    assert capture_calls[0]["source_id"] == source_id


def test_audio_source_api_starts_and_stops_monitoring(client, monkeypatch):
    create_response = client.post(
        "/api/audio-sources",
        json={
            "name": "运行监测声纹点",
            "source_kind": "rtsp",
            "stream_url": "rtsp://192.0.2.91/audio",
            "room": "配电房",
        },
    )
    assert create_response.status_code == 200
    source_id = create_response.json()["id"]
    calls = []

    def fake_start(captured_source_id, **kwargs):
        calls.append({"action": "start", "source_id": captured_source_id, **kwargs})
        return {
            "source_id": captured_source_id,
            "running": True,
            "interval_seconds": kwargs["interval_seconds"],
            "sample_seconds": kwargs["sample_seconds"],
        }

    def fake_stop(captured_source_id):
        calls.append({"action": "stop", "source_id": captured_source_id})
        return {"source_id": captured_source_id, "running": False}

    monkeypatch.setattr(main.audio_source_service, "start_monitoring", fake_start, raising=False)
    monkeypatch.setattr(main.audio_source_service, "stop_monitoring", fake_stop, raising=False)

    start_response = client.post(
        f"/api/audio-sources/{source_id}/monitoring/start",
        json={"interval_seconds": 2, "sample_seconds": 1, "operating_condition": "fan_start_stop"},
    )
    stop_response = client.post(f"/api/audio-sources/{source_id}/monitoring/stop")

    assert start_response.status_code == 200
    assert start_response.json()["running"] is True
    assert start_response.json()["interval_seconds"] == 2
    assert stop_response.status_code == 200
    assert stop_response.json()["running"] is False
    assert calls == [
        {
            "action": "start",
            "source_id": source_id,
            "interval_seconds": 2,
            "sample_seconds": 1,
            "operating_condition": "fan_start_stop",
        },
        {"action": "stop", "source_id": source_id},
    ]


def test_audio_source_update_ignores_runtime_only_fields_from_form_roundtrip(client):
    create_response = client.post(
        "/api/audio-sources",
        json={
            "name": "编辑回填测试",
            "source_kind": "rtsp",
            "stream_url": "rtsp://192.0.2.211/audio",
            "location": "初始位置",
        },
    )
    assert create_response.status_code == 200
    body = create_response.json()
    source_id = body["id"]

    update_response = client.put(
        f"/api/audio-sources/{source_id}",
        json={
            **body,
            "location": "更新后位置",
            "status": "error",
            "baseline_status": "failed",
            "baseline_profile": {"status": "failed"},
            "last_error": "should_be_ignored",
            "monitoring": {"running": True},
        },
    )
    assert update_response.status_code == 200
    updated = update_response.json()
    assert updated["location"] == "更新后位置"
    assert updated["status"] == "offline"
    assert updated["baseline_status"] == "none"
    assert updated["baseline_profile"] == {}
    assert updated["last_error"] == ""


def test_audio_source_api_trains_autoencoder_model(client, monkeypatch, tmp_path):
    create_response = client.post(
        "/api/audio-sources",
        json={
            "name": "模型训练声纹点",
            "source_kind": "rtsp",
            "stream_url": "rtsp://192.0.2.92/audio",
            "room": "配电房",
        },
    )
    assert create_response.status_code == 200
    source_id = create_response.json()["id"]
    calls = []

    def fake_train(captured_source_id, **kwargs):
        calls.append({"source_id": captured_source_id, **kwargs})
        source = main.audio_source_service.get_audio_source(captured_source_id)
        model_path = tmp_path / "audio-model.npz"
        model_path.write_bytes(b"model")
        source.baseline_status = "ready"
        source.baseline_profile = {
            **source.baseline_profile,
            "autoencoder": {
                "status": "ready",
                "model_kind": "numpy_linear_autoencoder",
                "model_path": str(model_path),
                "warning_threshold": 0.2,
                "critical_threshold": 0.4,
            },
        }
        main.audio_source_service.db.save_audio_source(source)
        return source.baseline_profile["autoencoder"]

    monkeypatch.setattr(main.audio_source_service, "train_autoencoder_model", fake_train)

    response = client.post(
        f"/api/audio-sources/{source_id}/autoencoder/train",
        json={
            "duration_seconds": 6,
            "threshold_sigma": 2.0,
            "latent_dim": 4,
        },
    )

    assert response.status_code == 200
    assert response.json()["baseline_profile"]["autoencoder"]["status"] == "ready"
    assert calls[0]["source_id"] == source_id
    assert calls[0]["duration_seconds"] == 6
    assert calls[0]["threshold_sigma"] == 2.0
    assert calls[0]["latent_dim"] == 4


def test_audio_source_api_trains_and_scores_autoencoder_with_offline_files(client, monkeypatch, tmp_path):
    create_response = client.post(
        "/api/audio-sources",
        json={
            "name": "离线声纹点",
            "source_kind": "file",
            "room": "配电房",
        },
    )
    assert create_response.status_code == 200
    source_id = create_response.json()["id"]
    normal_file = tmp_path / "normal.wav"
    abnormal_file = tmp_path / "abnormal.wav"
    normal_file.write_bytes(b"normal")
    abnormal_file.write_bytes(b"abnormal")
    calls = []

    def fake_train_files(captured_source_id, files, **kwargs):
        calls.append({"action": "train", "source_id": captured_source_id, "files": files, **kwargs})
        source = main.audio_source_service.get_audio_source(captured_source_id)
        source.baseline_status = "ready"
        source.baseline_profile = {
            **source.baseline_profile,
            "autoencoder": {
                "status": "ready",
                "model_kind": "numpy_linear_autoencoder",
                "model_path": str(tmp_path / "offline-model.npz"),
                "warning_threshold": 0.2,
                "critical_threshold": 0.4,
                "training_source": "offline_files",
            },
        }
        main.audio_source_service.db.save_audio_source(source)
        return source.baseline_profile["autoencoder"]

    def fake_score_file(captured_source_id, file_path, **kwargs):
        calls.append({"action": "score", "source_id": captured_source_id, "file_path": file_path, **kwargs})
        return {
            "source_id": captured_source_id,
            "anomaly_score": 0.8,
            "severity": "critical",
            "score_method": "autoencoder_file",
            "alarm_created": bool(kwargs.get("allow_alarm")),
        }

    monkeypatch.setattr(main.audio_source_service, "train_autoencoder_model_from_files", fake_train_files)
    monkeypatch.setattr(main.audio_source_service, "score_autoencoder_file", fake_score_file)

    train_response = client.post(
        f"/api/audio-sources/{source_id}/autoencoder/train-files",
        json={
            "files": [str(normal_file)],
            "threshold_sigma": 2.0,
            "latent_dim": 4,
        },
    )
    score_response = client.post(
        f"/api/audio-sources/{source_id}/autoencoder/score-file",
        json={
            "file_path": str(abnormal_file),
            "allow_alarm": True,
        },
    )

    assert train_response.status_code == 200
    assert train_response.json()["baseline_profile"]["autoencoder"]["training_source"] == "offline_files"
    assert score_response.status_code == 200
    assert score_response.json()["score_method"] == "autoencoder_file"
    assert calls[0]["action"] == "train"
    assert calls[0]["files"] == [str(normal_file)]
    assert calls[0]["threshold_sigma"] == 2.0
    assert calls[0]["latent_dim"] == 4
    assert calls[1]["action"] == "score"
    assert calls[1]["file_path"] == str(abnormal_file)
    assert calls[1]["allow_alarm"] is True


def test_audio_source_api_generates_offline_sample_files(client, tmp_path):
    output_dir = tmp_path / "generated-audio"

    response = client.post(
        "/api/audio-sources/offline-samples/generate",
        json={
            "output_dir": str(output_dir),
            "seconds": 1,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["output_dir"] == str(output_dir)
    assert len(payload["samples"]) == 3
    assert len(payload["normal_files"]) == 2
    assert payload["abnormal_file"].endswith("abnormal_high_frequency_2400hz.wav")
    for item in payload["samples"]:
        assert Path(item["path"]).exists()
        assert item["sample_rate"] == 16000
