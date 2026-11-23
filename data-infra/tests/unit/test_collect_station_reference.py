import hashlib
import json

import pytest

from mvp_pipeline.collect_station_reference import (
    STATION_REFERENCE_BRONZE_VERSION,
    artifact_paths,
    completed_artifact,
    parse_station_bytes,
    validate_args,
)


def station_raw():
    return (
        "# STN_ID LON LAT STN_KO FCT_ID LAW_ID\n"
        "108 126.9658 37.57142 서울 11B10101 1111017800\n"
        "159 129.0320 35.1047 부산 11H20201 2611010100\n"
    ).encode("euc-kr")


def test_parses_station_reference_and_finds_seoul():
    summary = parse_station_bytes(station_raw())

    assert summary["station_count"] == 2
    assert summary["seoul_station_108_found"] is True


def test_rejects_duplicate_station_ids():
    content = station_raw() + (
        "108 126.9658 37.57142 서울 11B10101 1111017800\n"
    ).encode("euc-kr")

    with pytest.raises(RuntimeError, match="중복"):
        parse_station_bytes(content)


def test_validates_reference_time_and_snapshot_id():
    validate_args("202609020900", "20260902")

    with pytest.raises(ValueError, match="snapshot-id"):
        validate_args("202609020900", "../bad")


def test_completed_artifact_checks_hash_and_reference_time(tmp_path):
    raw_path, metadata_path = artifact_paths(tmp_path, "20260902")
    raw_path.parent.mkdir(parents=True)
    content = station_raw()
    raw_path.write_bytes(content)
    metadata_path.write_text(
        json.dumps(
            {
                "bronze_version": STATION_REFERENCE_BRONZE_VERSION,
                "reference_time": "202609020900",
                "response_sha256": hashlib.sha256(content).hexdigest(),
            }
        ),
        encoding="utf-8",
    )

    assert completed_artifact(raw_path, metadata_path, "202609020900") is True

    raw_path.write_bytes(b"changed")
    assert completed_artifact(raw_path, metadata_path, "202609020900") is False
