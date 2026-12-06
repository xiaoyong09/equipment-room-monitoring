from backend.core.roi_alarm_rules import evaluate_roi_alarm_rules


def test_state_is_rule_marks_indicator_abnormal_with_metadata():
    result = evaluate_roi_alarm_rules(
        {
            "roi_id": "fault-light",
            "roi_type": "indicator",
            "state": "on",
            "value": 1.0,
            "is_abnormal": False,
            "severity": "normal",
        },
        [
            {
                "id": "fault-on",
                "name": "故障灯亮报警",
                "enabled": True,
                "condition": "state_is",
                "state": "on",
                "severity": "critical",
                "message": "故障报警灯亮",
            }
        ],
    )

    assert result["is_abnormal"] is True
    assert result["severity"] == "critical"
    assert result["rule_id"] == "fault-on"
    assert result["rule_name"] == "故障灯亮报警"
    assert result["rule_message"] == "故障报警灯亮"
    assert result["matched_rule"]["condition"] == "state_is"


def test_state_not_rule_marks_switch_outside_expected_state():
    result = evaluate_roi_alarm_rules(
        {
            "roi_id": "mode-switch",
            "roi_type": "switch",
            "state": "manual",
            "is_abnormal": False,
            "severity": "normal",
        },
        [
            {
                "id": "not-auto",
                "name": "不在自动档",
                "enabled": True,
                "condition": "state_not",
                "state": "auto",
                "severity": "warning",
            }
        ],
    )

    assert result["is_abnormal"] is True
    assert result["severity"] == "warning"
    assert result["rule_id"] == "not-auto"


def test_numeric_rules_support_gt_lt_and_outside_range():
    high = evaluate_roi_alarm_rules(
        {"roi_id": "current", "roi_type": "meter", "value": 88.0, "state": "normal", "is_abnormal": False},
        [{"id": "high", "enabled": True, "condition": "value_gt", "threshold": 80, "severity": "warning"}],
    )
    low = evaluate_roi_alarm_rules(
        {"roi_id": "pressure", "roi_type": "meter", "value": 0.12, "state": "normal", "is_abnormal": False},
        [{"id": "low", "enabled": True, "condition": "value_lt", "threshold": 0.2, "severity": "critical"}],
    )
    outside = evaluate_roi_alarm_rules(
        {"roi_id": "voltage", "roi_type": "meter", "value": 253.0, "state": "normal", "is_abnormal": False},
        [
            {
                "id": "range",
                "enabled": True,
                "condition": "value_outside_range",
                "min": 210,
                "max": 240,
                "severity": "error",
            }
        ],
    )

    assert high["rule_id"] == "high"
    assert high["severity"] == "warning"
    assert low["rule_id"] == "low"
    assert low["severity"] == "critical"
    assert outside["rule_id"] == "range"
    assert outside["severity"] == "error"


def test_unavailable_rule_matches_unavailable_state():
    result = evaluate_roi_alarm_rules(
        {
            "roi_id": "meter-1",
            "roi_type": "meter",
            "state": "unavailable",
            "value": None,
            "is_abnormal": False,
            "severity": "info",
        },
        [
            {
                "id": "meter-unreadable",
                "enabled": True,
                "condition": "unavailable",
                "severity": "info",
                "message": "仪表不可读，请检查画面",
            }
        ],
    )

    assert result["is_abnormal"] is True
    assert result["severity"] == "info"
    assert result["rule_message"] == "仪表不可读，请检查画面"


def test_disabled_and_malformed_rules_are_ignored():
    base = {
        "roi_id": "run-light",
        "roi_type": "indicator",
        "state": "on",
        "is_abnormal": False,
        "severity": "normal",
    }

    result = evaluate_roi_alarm_rules(
        base,
        [
            {"id": "disabled", "enabled": False, "condition": "state_is", "state": "on", "severity": "critical"},
            {"id": "missing-condition", "enabled": True, "state": "on", "severity": "critical"},
            "not-a-rule",
        ],
    )

    assert result == base
