from datetime import UTC, datetime, timedelta

import pytest

from backend.core.shadow_release import ShadowReleaseStore


class MutableClock:
    def __init__(self, value):
        self.value = value

    def __call__(self):
        return self.value


def test_shadow_store_collects_strata_and_requires_seven_days(tmp_path):
    clock = MutableClock(datetime(2026, 7, 1, tzinfo=UTC))
    store = ShadowReleaseStore(tmp_path, clock=clock)
    run = store.start("candidate-v2", "production-v1", "qa")
    updated = store.record_observations(
        run["run_id"],
        [
            {
                "room": "room-a",
                "camera_id": "cam-a",
                "roi_type": "fire",
                "day_night": "day",
                "load_mode": "full",
                "reference_state": "normal",
                "candidate_state": "normal",
            }
        ],
    )
    assert updated["counters"]["sample_total"] == 1
    assert next(iter(updated["strata"].values()))["agreement_rate"] == 1.0

    clock.value += timedelta(days=7, seconds=1)
    completed = store.complete(run["run_id"], "qa")
    assert completed["validation"]["ready"] is True
    assert completed["promotion_action"] == "human_approval_required"
    assert (tmp_path / "shadow-evaluation-report.json").exists()
    assert (tmp_path / "shadow-evaluation-validation-latest.json").exists()


def test_shadow_store_blocks_bad_candidate_and_post_completion_writes(tmp_path):
    store = ShadowReleaseStore(tmp_path)
    with pytest.raises(ValueError):
        store.start("same", "same", "qa")
    run = store.start("candidate", "reference", "qa")
    completed = store.complete(run["run_id"], "qa")
    assert completed["validation"]["ready"] is False
    with pytest.raises(ValueError):
        store.record_observations(run["run_id"], [])
