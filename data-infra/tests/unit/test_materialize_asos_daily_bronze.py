import json

import pytest

from mvp_pipeline.materialize_asos_daily_bronze import (
    materialize_asos_daily_bronze,
)


def write_station(root, station_id, rows):
    path = root / f"station={station_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "metadata": {
                    "station_id": station_id,
                    "start_date": "20250101",
                    "end_date": "20250103",
                    "total_count": len(rows),
                    "api_request_count": 1,
                },
                "rows": rows,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_materialize_keeps_only_requested_day_and_provenance(tmp_path):
    source = tmp_path / "asos"
    output = tmp_path / "date=2025-01-02"
    write_station(
        source,
        "108",
        [
            {"stnId": "108", "tm": "2025-01-01", "avgTa": "1.0"},
            {"stnId": "108", "tm": "2025-01-02", "avgTa": "2.0"},
        ],
    )
    write_station(source, "159", [])

    report = materialize_asos_daily_bronze(
        source,
        output,
        "2025-01-02",
        ["108", "159"],
    )

    station = json.loads((output / "station=108.json").read_text(encoding="utf-8"))
    assert station["rows"] == [{"stnId": "108", "tm": "2025-01-02", "avgTa": "2.0"}]
    assert station["metadata"]["total_count"] == 1
    assert station["metadata"]["api_request_count"] == 0
    assert station["metadata"]["materialization_type"] == "BACKFILL_DAILY_SLICE"
    assert report["output_file_count"] == 2
    assert report["row_count"] == 1
    assert report["empty_station_ids"] == ["159"]


def test_materialize_rejects_duplicate_station_day(tmp_path):
    source = tmp_path / "asos"
    write_station(
        source,
        "108",
        [
            {"stnId": "108", "tm": "2025-01-02"},
            {"stnId": "108", "tm": "2025-01-02"},
        ],
    )

    with pytest.raises(RuntimeError, match="중복 행"):
        materialize_asos_daily_bronze(
            source,
            tmp_path / "output",
            "2025-01-02",
            ["108"],
        )


def test_materialize_rejects_missing_station_file(tmp_path):
    with pytest.raises(RuntimeError, match="원본이 없습니다"):
        materialize_asos_daily_bronze(
            tmp_path / "asos",
            tmp_path / "output",
            "2025-01-02",
            ["108"],
        )
