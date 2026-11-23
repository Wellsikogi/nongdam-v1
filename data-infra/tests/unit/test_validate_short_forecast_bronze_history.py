import hashlib
import json
from datetime import datetime

from mvp_pipeline.collect_short_forecast_grid_history import (
    EXPECTED_VALUE_COUNT,
    SEOUL_TZ,
    artifact_paths,
    build_metadata,
    build_request_specs,
)
from mvp_pipeline.common import write_json
from mvp_pipeline.validate_short_forecast_bronze_history import (
    completed_issue_times,
    validate_artifact,
    validate_history,
    validate_manifest,
)


def test_completed_issue_times_selects_only_manifest_finished_directories(tmp_path):
    issues = [datetime(2023, 8, day, 8, tzinfo=SEOUL_TZ) for day in (1, 2, 3)]
    for issue_at in issues[:2]:
        path = tmp_path / f"issue={issue_at.strftime('%Y%m%d%H')}" / "manifest.json"
        write_json(path, {"status": "PASS"})

    completed, incomplete = completed_issue_times(tmp_path, issues)

    assert completed == issues[:2]
    assert incomplete == issues[2:]


def test_manifest_requires_all_150_requests(tmp_path):
    issue_at = datetime(2023, 8, 1, 8, tzinfo=SEOUL_TZ)
    path = tmp_path / "manifest.json"
    write_json(
        path,
        {
            "status": "PASS",
            "bronze_version": "mvp_short_forecast_grid_bronze_v1",
            "tmfc": "2023080108",
            "expected_request_count": 150,
            "saved_request_count": 149,
            "skipped_request_count": 0,
            "horizons": [1, 2, 3],
            "variables": ["PCP", "TMN", "TMP", "TMX"],
        },
    )
    errors = []

    validate_manifest(path, issue_at, 150, errors)

    assert errors == ["manifest 불일치: 2023080108: ['completed_request_count']"]


def test_manifest_accepts_complete_d3_only_collection(tmp_path):
    issue_at = datetime(2023, 8, 1, 23, tzinfo=SEOUL_TZ)
    path = tmp_path / "manifest.json"
    write_json(
        path,
        {
            "status": "PASS",
            "bronze_version": "mvp_short_forecast_grid_bronze_v1",
            "tmfc": "2023080123",
            "expected_request_count": 50,
            "saved_request_count": 50,
            "skipped_request_count": 0,
            "horizons": [3],
            "variables": ["PCP", "TMN", "TMP", "TMX"],
        },
    )
    errors = []

    validate_manifest(path, issue_at, 50, errors, horizons=[3])

    assert errors == []


def test_partial_history_uses_selected_horizon_request_count(tmp_path):
    report = validate_history(
        tmp_path,
        datetime(2023, 8, 1, tzinfo=SEOUL_TZ).date(),
        datetime(2023, 8, 2, tzinfo=SEOUL_TZ).date(),
        23,
        allow_incomplete=True,
        horizons=[3],
    )

    assert report["status"] == "PASS_PARTIAL"
    assert report["horizons"] == [3]
    assert report["expected_requests_per_issue"] == 50
    assert report["expected_artifact_count"] == 100


def test_artifact_verifies_sha_and_grid_metadata(tmp_path):
    issue_at = datetime(2023, 8, 1, 8, tzinfo=SEOUL_TZ)
    spec = build_request_specs(issue_at)[0]
    raw_path, metadata_path = artifact_paths(tmp_path, spec)
    content = ("0 " * EXPECTED_VALUE_COUNT).encode()
    summary = {
        "received_value_count": EXPECTED_VALUE_COUNT,
        "missing_value_count": 0,
        "valid_value_count": EXPECTED_VALUE_COUNT,
        "valid_minimum": 0.0,
        "valid_maximum": 0.0,
    }
    raw_path.parent.mkdir(parents=True)
    raw_path.write_bytes(content)
    metadata = build_metadata(spec, content, summary, 1)
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    errors = []

    result = validate_artifact(tmp_path, spec, errors)

    assert errors == []
    assert result["sha256"] == hashlib.sha256(content).hexdigest()

    raw_path.write_bytes(content + b"1")
    errors = []
    validate_artifact(tmp_path, spec, errors)
    assert "response_byte_size" in errors[0]
    assert "response_sha256" in errors[0]
