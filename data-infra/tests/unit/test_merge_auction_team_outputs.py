import hashlib
import json

import pytest

from mvp_pipeline.merge_auction_team_outputs import (
    merge_team_outputs,
    rows_sha256,
)


def write_worker(root, *, worker="B", rows=None, year=2024, month=4):
    rows = [] if rows is None else rows
    start = f"{year:04d}-{month:02d}-01"
    end_day = 31 if month in {1, 3, 5, 7, 8, 10, 12} else 30
    if month == 2:
        end_day = 29 if year % 4 == 0 else 28
    end = f"{year:04d}-{month:02d}-{end_day:02d}"
    path = (
        root
        / f"year={year:04d}"
        / f"month={month:02d}"
        / "market=110001"
        / "item=SOYBEAN.json"
    )
    path.parent.mkdir(parents=True)
    payload = {
        "metadata": {
            "request_start_date": start,
            "request_end_date": end,
            "market_code": "110001",
            "collection_code": "SOYBEAN",
            "total_count": len(rows),
        },
        "rows": rows,
    }
    content = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    path.write_bytes(content)
    path.with_suffix(".done").write_text(
        json.dumps(
            {
                "request_start_date": start,
                "request_end_date": end,
                "market_code": "110001",
                "collection_code": "SOYBEAN",
                "file_size": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        ),
        encoding="utf-8",
    )
    (root / f"worker_{worker}_status.json").write_text(
        json.dumps(
            {
                "worker": worker,
                "expected_partitions": 1,
                "completed_partitions": 1,
                "status": "PASS",
            }
        ),
        encoding="utf-8",
    )
    return path


def test_rows_hash_ignores_dictionary_key_order():
    assert rows_sha256([{"a": 1, "b": 2}]) == rows_sha256([{"b": 2, "a": 1}])


def test_merge_copies_valid_new_partition(tmp_path):
    source = tmp_path / "team"
    destination = tmp_path / "bronze"
    write_worker(source)

    report = merge_team_outputs(
        [source],
        destination,
        market_codes={"110001"},
        collection_codes={"SOYBEAN"},
    )

    assert report["status"] == "PASS"
    assert report["copied_partition_count"] == 1
    assert (
        destination / "year=2024/month=04/market=110001/item=SOYBEAN.json"
    ).is_file()


def test_merge_keeps_semantically_identical_existing_partition(tmp_path):
    source = tmp_path / "team"
    destination = tmp_path / "bronze"
    source_path = write_worker(source)
    destination_path = (
        destination / "year=2024/month=04/market=110001/item=SOYBEAN.json"
    )
    destination_path.parent.mkdir(parents=True)
    destination_path.write_bytes(source_path.read_bytes())

    report = merge_team_outputs(
        [source],
        destination,
        market_codes={"110001"},
        collection_codes={"SOYBEAN"},
    )

    assert report["status"] == "PASS"
    assert report["identical_existing_partition_count"] == 1
    assert report["copied_partition_count"] == 0


def test_merge_rejects_different_existing_rows_without_overwrite(tmp_path):
    source = tmp_path / "team"
    destination = tmp_path / "bronze"
    write_worker(source, rows=[])
    destination_path = (
        destination / "year=2024/month=04/market=110001/item=SOYBEAN.json"
    )
    destination_path.parent.mkdir(parents=True)
    destination_payload = {
        "metadata": {
            "request_start_date": "2024-04-01",
            "request_end_date": "2024-04-30",
            "market_code": "110001",
            "collection_code": "SOYBEAN",
            "total_count": 1,
        },
        "rows": [{"different": True}],
    }
    destination_path.write_text(json.dumps(destination_payload), encoding="utf-8")

    report = merge_team_outputs(
        [source],
        destination,
        market_codes={"110001"},
        collection_codes={"SOYBEAN"},
    )

    assert report["status"] == "FAIL_CONFLICT"
    assert report["conflict_partition_count"] == 1
    assert json.loads(destination_path.read_text(encoding="utf-8"))["rows"] == [
        {"different": True}
    ]


def test_merge_rejects_incomplete_worker_status(tmp_path):
    source = tmp_path / "team"
    destination = tmp_path / "bronze"
    write_worker(source)
    status_path = source / "worker_B_status.json"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    status["status"] = "INCOMPLETE"
    status_path.write_text(json.dumps(status), encoding="utf-8")

    with pytest.raises(RuntimeError, match="완료되지 않은 담당 결과"):
        merge_team_outputs(
            [source],
            destination,
            market_codes={"110001"},
            collection_codes={"SOYBEAN"},
        )


def test_merge_accepts_2022_when_explicitly_allowed(tmp_path):
    source = tmp_path / "team"
    destination = tmp_path / "bronze"
    write_worker(source, worker="Y22B", year=2022, month=6)

    report = merge_team_outputs(
        [source],
        destination,
        market_codes={"110001"},
        collection_codes={"SOYBEAN"},
        start_month="2022-01",
        end_month="2022-12",
    )

    assert report["status"] == "PASS"
    assert report["allowed_month_range"] == ["2022-01", "2022-12"]
    assert (
        destination / "year=2022/month=06/market=110001/item=SOYBEAN.json"
    ).is_file()


def test_merge_rejects_2022_with_default_operational_range(tmp_path):
    source = tmp_path / "team"
    destination = tmp_path / "bronze"
    write_worker(source, worker="Y22B", year=2022, month=6)

    with pytest.raises(RuntimeError, match="계약 기간 밖"):
        merge_team_outputs(
            [source],
            destination,
            market_codes={"110001"},
            collection_codes={"SOYBEAN"},
        )
