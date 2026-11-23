import hashlib
import json
from datetime import date

from mvp_pipeline.collect_mid_forecast_history import SEOUL_TZ
from mvp_pipeline.contracts import MID_FORECAST_BRONZE_VERSION
from mvp_pipeline.validate_mid_forecast_bronze_history import validate_history


def write_source(issue_dir, source, content, stats):
    raw_bytes = content.encode("euc-kr")
    (issue_dir / f"{source}_raw.txt").write_bytes(raw_bytes)
    metadata = {
        "bronze_version": MID_FORECAST_BRONZE_VERSION,
        "source": source,
        "tmfc": "2023080106",
        "source_encoding": "euc-kr",
        "response_byte_size": len(raw_bytes),
        "response_sha256": hashlib.sha256(raw_bytes).hexdigest(),
        **stats,
    }
    (issue_dir / f"{source}.metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False), encoding="utf-8"
    )


def test_validate_history_detects_complete_issue(tmp_path, monkeypatch):
    issue_dir = tmp_path / "issue=2023080106"
    issue_dir.mkdir()
    manifest = {
        "status": "PASS",
        "bronze_version": MID_FORECAST_BRONZE_VERSION,
        "tmfc": "2023080106",
        "expected_source_count": 2,
        "saved_source_count": 2,
        "skipped_source_count": 0,
    }
    (issue_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )

    def fake_validate(content, source, issue_at):
        assert issue_at.tzinfo == SEOUL_TZ
        return {
            "data_line_count": 1,
            "target_d4_d7_row_count": 1,
            "forecast_region_count": 1,
        }

    monkeypatch.setattr(
        "mvp_pipeline.validate_mid_forecast_bronze_history.validate_forecast_bytes",
        fake_validate,
    )
    stats = {
        "data_line_count": 1,
        "target_d4_d7_row_count": 1,
        "forecast_region_count": 1,
    }
    write_source(issue_dir, "mid_temperature", "temperature", stats)
    write_source(issue_dir, "mid_land", "land", stats)

    report = validate_history(tmp_path, date(2023, 8, 1), date(2023, 8, 1), 6)

    assert report["status"] == "PASS"
    assert report["validated_issue_count"] == 1
    assert report["validated_source_count"] == 2
    assert report["error_count"] == 0


def test_validate_history_fails_on_missing_manifest(tmp_path):
    report = validate_history(tmp_path, date(2023, 8, 1), date(2023, 8, 1), 6)

    assert report["status"] == "FAIL"
    assert report["validated_issue_count"] == 0
    assert report["validated_source_count"] == 0
    assert report["error_count"] > 0
