import hashlib
import json

import pytest

from mvp_pipeline.collect_standard_code_snapshots import (
    STANDARD_CODE_BRONZE_VERSION,
    artifact_paths,
    completed_page,
    parse_page_bytes,
    validate_snapshot_id,
)


def payload_bytes(items, total_count=1, page_no=1):
    return json.dumps(
        {
            "response": {
                "header": {"resultCode": "00", "resultMsg": "정상"},
                "body": {
                    "items": {"item": items},
                    "totalCount": total_count,
                    "pageNo": page_no,
                },
            }
        },
        ensure_ascii=False,
    ).encode()


def test_parses_and_validates_standard_code_page():
    parsed = parse_page_bytes(
        payload_bytes([{"unit_cd": "12", "unit_nm": "kg"}]), "units"
    )

    assert parsed["total_count"] == 1
    assert parsed["items"][0]["unit_nm"] == "kg"


def test_rejects_missing_required_fields():
    with pytest.raises(RuntimeError, match="필수 필드"):
        parse_page_bytes(payload_bytes([{"unit_cd": "12"}]), "units")


def test_snapshot_id_rejects_path_characters():
    with pytest.raises(ValueError, match="snapshot-id"):
        validate_snapshot_id("../bad")


def test_completed_page_checks_hash_and_identity(tmp_path):
    raw_path, metadata_path = artifact_paths(tmp_path, "20260902", "units", 1)
    raw_path.parent.mkdir(parents=True)
    content = payload_bytes([{"unit_cd": "12", "unit_nm": "kg"}])
    raw_path.write_bytes(content)
    metadata_path.write_text(
        json.dumps(
            {
                "bronze_version": STANDARD_CODE_BRONZE_VERSION,
                "endpoint": "units",
                "page_no": 1,
                "response_sha256": hashlib.sha256(content).hexdigest(),
            }
        ),
        encoding="utf-8",
    )

    assert completed_page(raw_path, metadata_path, "units", 1) is True

    raw_path.write_bytes(b"changed")
    assert completed_page(raw_path, metadata_path, "units", 1) is False
