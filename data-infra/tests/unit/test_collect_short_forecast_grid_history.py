import json
from datetime import datetime, timedelta, timezone

import pytest

from mvp_pipeline.collect_short_forecast_grid_history import (
    SHORT_FORECAST_BRONZE_VERSION,
    DailyQuotaExceeded,
    artifact_paths,
    build_request_specs,
    completed_artifact,
    fetch_grid,
    parse_grid_bytes,
    remove_artifact_pair,
    seconds_until_next_kst_day,
    validate_execution_plan,
)


def issue_at():
    return datetime(2025, 8, 28, 8, tzinfo=timezone.utc)


def test_builds_150_requests_for_d1_to_d3_daily_features():
    specs = build_request_specs(issue_at())

    assert len(specs) == 150
    assert len({(spec["valid_at"], spec["variable"]) for spec in specs}) == 150
    assert {spec["horizon_day"] for spec in specs} == {1, 2, 3}
    assert {spec["variable"] for spec in specs} == {"TMP", "PCP", "TMN", "TMX"}


def test_seconds_until_next_kst_day_includes_grace_period():
    kst = timezone(timedelta(hours=9))
    now = datetime(2026, 9, 9, 23, 59, tzinfo=kst)

    assert seconds_until_next_kst_day(now, grace_seconds=300) == 360


def test_daily_limit_is_not_retried_as_a_normal_request():
    class Response:
        status_code = 403
        content = '{"message":"일일 최대 호출 용량 제한"}'.encode()

    class Session:
        calls = 0

        def get(self, *_args, **_kwargs):
            self.calls += 1
            return Response()

    session = Session()
    spec = build_request_specs(issue_at(), horizons=(1,))[0]

    with pytest.raises(DailyQuotaExceeded):
        fetch_grid(session, "secret", spec, timeout_seconds=1, max_attempts=3)
    assert session.calls == 1


def test_parses_numeric_grid_and_counts_missing_sentinel():
    summary = parse_grid_bytes(b"1,2,-99,4", "PCP", expected_count=4)

    assert summary == {
        "received_value_count": 4,
        "missing_value_count": 1,
        "valid_value_count": 3,
        "valid_minimum": 1.0,
        "valid_maximum": 4.0,
    }


def test_rejects_wrong_grid_size():
    with pytest.raises(RuntimeError, match="격자 개수"):
        parse_grid_bytes(b"1,2,3", "TMP", expected_count=4)


def test_large_plan_requires_explicit_confirmation_except_dry_run():
    with pytest.raises(RuntimeError, match="confirm-large-run"):
        validate_execution_plan(301, confirm_large_run=False, dry_run=False)

    validate_execution_plan(301, confirm_large_run=False, dry_run=True)
    validate_execution_plan(301, confirm_large_run=True, dry_run=False)


def test_completed_artifact_checks_request_identity_and_hash(tmp_path):
    spec = build_request_specs(issue_at(), horizons=(1,))[0]
    raw_path, metadata_path = artifact_paths(tmp_path, spec)
    raw_path.parent.mkdir(parents=True)
    content = b"sample-grid"
    raw_path.write_bytes(content)
    metadata_path.write_text(
        json.dumps(
            {
                "bronze_version": SHORT_FORECAST_BRONZE_VERSION,
                "tmfc": spec["issue_at"].strftime("%Y%m%d%H"),
                "tmef": spec["valid_at"].strftime("%Y%m%d%H"),
                "variable": spec["variable"],
                "received_value_count": 149 * 253,
                "response_sha256": __import__("hashlib").sha256(content).hexdigest(),
            }
        ),
        encoding="utf-8",
    )

    assert completed_artifact(raw_path, metadata_path, spec) is True

    raw_path.write_bytes(b"changed")
    assert completed_artifact(raw_path, metadata_path, spec) is False


def test_removes_only_incomplete_artifact_pair(tmp_path):
    raw_path = tmp_path / "grid.txt"
    metadata_path = tmp_path / "grid.metadata.json"
    unrelated_path = tmp_path / "keep.txt"
    raw_path.write_bytes(b"incomplete")
    metadata_path.write_text("{}", encoding="utf-8")
    unrelated_path.write_text("keep", encoding="utf-8")

    remove_artifact_pair(raw_path, metadata_path)

    assert not raw_path.exists()
    assert not metadata_path.exists()
    assert unrelated_path.read_text(encoding="utf-8") == "keep"
