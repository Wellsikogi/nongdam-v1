"""관측소별 ASOS Backfill 원본을 날짜별 Bronze 묶음으로 분리한다."""

import argparse
import json
from datetime import date
from pathlib import Path

from mvp_pipeline.collect_asos_history import load_selected_stations
from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso, write_json

DEFAULT_STATION_SELECTION = Path("data/mvp/reference/asos_station_selection.csv")


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--observation-date", required=True, help="YYYY-MM-DD")
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument(
        "--station-selection",
        type=Path,
        default=DEFAULT_STATION_SELECTION,
    )
    return parser.parse_args()


def materialize_asos_daily_bronze(
    input_root,
    output_root,
    observation_date,
    station_ids,
):
    input_root = Path(input_root)
    output_root = Path(output_root)
    day = date.fromisoformat(str(observation_date)).isoformat()
    compact_day = day.replace("-", "")
    records = []
    total_rows = 0

    for station_id in station_ids:
        source = input_root / f"station={station_id}.json"
        if not source.is_file():
            raise RuntimeError(f"ASOS Backfill 원본이 없습니다: {source}")
        payload = json.loads(source.read_text(encoding="utf-8"))
        metadata = payload.get("metadata")
        rows = payload.get("rows")
        if not isinstance(metadata, dict) or not isinstance(rows, list):
            raise RuntimeError(f"ASOS Bronze 형식이 잘못됐습니다: {source}")
        if str(metadata.get("station_id", "")).strip() != str(station_id):
            raise RuntimeError(f"ASOS 관측소 ID가 파일명과 다릅니다: {source}")

        selected = [row for row in rows if str(row.get("tm", "")).strip() == day]
        if len(selected) > 1:
            raise RuntimeError(
                f"ASOS 관측소·날짜 중복 행이 있습니다: {station_id}/{day}"
            )

        daily_metadata = dict(metadata)
        daily_metadata.update(
            {
                "start_date": compact_day,
                "end_date": compact_day,
                "total_count": len(selected),
                "total_pages": 1 if selected else 0,
                "api_request_count": 0,
                "materialization_type": "BACKFILL_DAILY_SLICE",
                "materialized_at": now_seoul_iso(),
                "source_backfill_file": str(source),
                "source_backfill_start_date": metadata.get("start_date"),
                "source_backfill_end_date": metadata.get("end_date"),
            }
        )
        destination = output_root / source.name
        write_json(destination, {"metadata": daily_metadata, "rows": selected})
        records.append(
            {
                "station_id": str(station_id),
                "source": str(source),
                "destination": str(destination),
                "row_count": len(selected),
            }
        )
        total_rows += len(selected)

    empty_station_ids = [row["station_id"] for row in records if row["row_count"] == 0]
    return {
        "status": "PASS",
        "schema_version": "asos_daily_bronze_materialization_v1",
        "observation_date": day,
        "expected_station_count": len(station_ids),
        "output_file_count": len(records),
        "row_count": total_rows,
        "empty_station_count": len(empty_station_ids),
        "empty_station_ids": empty_station_ids,
        "source_root": str(input_root),
        "output_root": str(output_root),
        "files": records,
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    stations = load_selected_stations(args.station_selection)
    report = materialize_asos_daily_bronze(
        args.input_root,
        args.output_root,
        args.observation_date,
        [row["station_id"] for row in stations],
    )
    write_json(args.report, report)
    print("observation date:", report["observation_date"])
    print("station files:", report["output_file_count"])
    print("rows:", report["row_count"])
    print("empty stations:", report["empty_station_count"])
    print("output:", Path(report["output_root"]).resolve())
    print("report:", args.report.resolve())
    print("PASS: ASOS Backfill을 날짜별 Bronze 묶음으로 분리했습니다.")


if __name__ == "__main__":
    main()
