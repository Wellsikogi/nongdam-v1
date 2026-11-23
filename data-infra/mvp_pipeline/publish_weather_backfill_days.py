"""완료된 날씨 Backfill 원본을 날짜별 HDFS Bronze로 안전하게 발행한다."""

import argparse
import json
import os
import shutil
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path, PurePosixPath

from mvp_pipeline.collect_asos_history import load_selected_stations
from mvp_pipeline.collect_mid_forecast_history import (
    iter_issue_times as mid_issue_times,
)
from mvp_pipeline.collect_short_forecast_grid_history import (
    SEOUL_TZ,
    artifact_paths,
    build_request_specs,
)
from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso, write_json
from mvp_pipeline.hdfs_storage import (
    WebHdfsClient,
    hdfs_settings_from_env,
    matches_manifest_destination,
    publish_path,
)
from mvp_pipeline.materialize_asos_daily_bronze import (
    materialize_asos_daily_bronze,
)
from mvp_pipeline.validate_mid_forecast_bronze_history import (
    validate_issue as validate_mid_issue,
)
from mvp_pipeline.validate_short_forecast_bronze_history import (
    validate_artifact as validate_short_artifact,
)

EXPECTED_FILE_COUNTS = {
    "asos": 97,
    "short_d12": 201,
    "short_d3": 101,
    "mid": 5,
}
LEGACY_SHORT_D123_FILE_COUNT = 301


def parse_iso_date(value):
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "날짜는 YYYY-MM-DD 형식이어야 합니다."
        ) from error


def iter_dates(start, end):
    if start > end:
        raise ValueError("시작일은 종료일보다 늦을 수 없습니다.")
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def issue_datetime(issue_date, hour):
    return datetime(
        issue_date.year,
        issue_date.month,
        issue_date.day,
        hour,
        tzinfo=SEOUL_TZ,
    )


def component_destinations(issue_date, hdfs_root):
    compact = issue_date.strftime("%Y%m%d")
    observation_date = issue_date - timedelta(days=1)
    root = PurePosixPath(hdfs_root)
    return {
        "asos": str(
            root.joinpath(
                "bronze", "weather", "asos", f"date={observation_date.isoformat()}"
            )
        ),
        "short_d12": str(
            root.joinpath("bronze", "weather", "short_forecast", f"issue={compact}08")
        ),
        "short_d3": str(
            root.joinpath("bronze", "weather", "short_forecast", f"issue={compact}23")
        ),
        "mid": str(
            root.joinpath("bronze", "weather", "mid_forecast", f"issue={compact}06")
        ),
    }


def local_component_paths(asos_root, short_root, mid_root, issue_date):
    compact = issue_date.strftime("%Y%m%d")
    return {
        "asos_root": Path(asos_root),
        "short_d12": Path(short_root) / f"issue={compact}08",
        "short_d3": Path(short_root) / f"issue={compact}23",
        "mid": Path(mid_root) / f"issue={compact}06",
    }


def missing_local_components(paths, station_ids):
    missing = []
    if any(
        not (paths["asos_root"] / f"station={station_id}.json").is_file()
        for station_id in station_ids
    ):
        missing.append("asos")
    for component in ("short_d12", "short_d3", "mid"):
        if not (paths[component] / "manifest.json").is_file():
            missing.append(component)
    return missing


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"JSON을 읽을 수 없습니다: {path}") from error


def validate_short_source(input_root, issue_at, horizons):
    issue_text = issue_at.strftime("%Y%m%d%H")
    manifest_path = Path(input_root) / f"issue={issue_text}" / "manifest.json"
    manifest = read_json(manifest_path)
    required_horizons = sorted(set(horizons))
    available_horizons = sorted(set(manifest.get("horizons") or []))
    manifest_checks = {
        "status": manifest.get("status") == "PASS",
        "tmfc": manifest.get("tmfc") == issue_text,
        "horizons": set(required_horizons).issubset(available_horizons),
    }
    failed = [name for name, passed in manifest_checks.items() if not passed]
    if failed:
        raise RuntimeError(f"단기예보 manifest 불일치: {issue_text}: {failed}")

    errors = []
    artifacts = []
    for spec in build_request_specs(issue_at, required_horizons):
        result = validate_short_artifact(Path(input_root), spec, errors)
        if result is not None:
            artifacts.append((spec, result))
    if errors:
        raise RuntimeError(f"단기예보 원본 검증 실패: {errors[:5]}")
    expected = len(build_request_specs(issue_at, required_horizons))
    if len(artifacts) != expected:
        raise RuntimeError(
            f"단기예보 검증 원본 수 불일치: {len(artifacts)} != {expected}"
        )
    return manifest, artifacts


def link_or_copy(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, destination)
    except OSError:
        shutil.copy2(source, destination)


def stage_short_source(input_root, stage_root, issue_at, horizons):
    source_manifest, artifacts = validate_short_source(input_root, issue_at, horizons)
    issue_text = issue_at.strftime("%Y%m%d%H")
    source_issue = Path(input_root) / f"issue={issue_text}"
    stage_issue = Path(stage_root)
    for spec, _ in artifacts:
        raw_path, metadata_path = artifact_paths(input_root, spec)
        for source in (raw_path, metadata_path):
            link_or_copy(source, stage_issue / source.relative_to(source_issue))

    normalized_manifest = {
        **source_manifest,
        "expected_request_count": len(artifacts),
        "saved_request_count": 0,
        "skipped_request_count": len(artifacts),
        "api_request_attempt_count": 0,
        "horizons": sorted(set(horizons)),
        "materialization_type": "BACKFILL_HORIZON_FILTER",
        "source_horizons": source_manifest.get("horizons"),
        "materialized_at": now_seoul_iso(),
    }
    write_json(stage_issue / "manifest.json", normalized_manifest)
    return {
        "source": str(stage_issue),
        "file_count": len(artifacts) * 2 + 1,
        "artifact_count": len(artifacts),
        "horizons": sorted(set(horizons)),
    }


def validate_mid_source(input_root, issue_date):
    errors = []
    issue_at = next(mid_issue_times(issue_date, issue_date, 6))
    results = validate_mid_issue(Path(input_root), issue_at, errors)
    if errors:
        raise RuntimeError(f"중기예보 원본 검증 실패: {errors[:5]}")
    if len(results) != 2:
        raise RuntimeError(f"중기예보 원본 종류 수 불일치: {len(results)} != 2")
    return results


def validate_existing_manifest(
    client,
    destination,
    expected_file_count,
    *,
    accepted_legacy_file_counts=(),
):
    manifest_path = f"{destination}/_upload_manifest.json"
    if not client.exists(manifest_path):
        return None
    manifest = json.loads(client.open_bytes(manifest_path).decode("utf-8"))
    if not matches_manifest_destination(manifest.get("destination"), destination):
        raise RuntimeError(f"HDFS manifest 목적지가 다릅니다: {manifest_path}")
    file_count = int(manifest.get("file_count", 0))
    if file_count == expected_file_count:
        return file_count

    if file_count in set(accepted_legacy_file_counts):
        # 23시 D+3 분리 전 Smoke 자료는 08시 폴더에 D+1~D+3을 함께
        # 올렸다. 검증 업로드가 완료된 원본만 읽기 호환하고, 신규 발행은
        # 계속 현재 계약(08시 D+1~D+2)으로 제한한다.
        files = manifest.get("files") or []
        legacy_checks = (
            manifest.get("verification_enabled") is True,
            int(manifest.get("verified_file_count", 0)) == file_count,
            len(files) == file_count,
            str(manifest.get("source", "")).endswith(destination.rsplit("/", 1)[-1]),
        )
        if all(legacy_checks):
            return file_count
        raise RuntimeError(
            f"검증되지 않은 레거시 HDFS 날씨 Bronze manifest입니다: {manifest_path}"
        )

    if file_count != expected_file_count:
        raise RuntimeError(
            "HDFS 날씨 Bronze 파일 수가 계약과 다릅니다: "
            f"{manifest_path}: {file_count} != {expected_file_count}"
        )


def accepted_legacy_file_counts(component):
    if component == "short_d12":
        return (LEGACY_SHORT_D123_FILE_COUNT,)
    return ()


def publish_day(
    issue_date,
    *,
    asos_root,
    short_root,
    mid_root,
    station_ids,
    staging_root,
    quality_root,
    client,
    hdfs_root,
    verify_upload=False,
):
    local_paths = local_component_paths(asos_root, short_root, mid_root, issue_date)
    missing = missing_local_components(local_paths, station_ids)
    if missing:
        return {
            "issue_date": issue_date.isoformat(),
            "status": "PENDING",
            "missing_components": missing,
        }

    destinations = component_destinations(issue_date, hdfs_root)
    existing = {
        component: validate_existing_manifest(
            client,
            destination,
            EXPECTED_FILE_COUNTS[component],
            accepted_legacy_file_counts=accepted_legacy_file_counts(component),
        )
        for component, destination in destinations.items()
    }
    if all(file_count is not None for file_count in existing.values()):
        return {
            "issue_date": issue_date.isoformat(),
            "status": "ALREADY_PUBLISHED",
            "destinations": destinations,
        }

    observation_date = issue_date - timedelta(days=1)
    day_stage_parent = Path(staging_root)
    day_stage_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(
        prefix=f"issue={issue_date:%Y%m%d}-", dir=day_stage_parent
    ) as temporary:
        temporary = Path(temporary)
        asos_stage = temporary / "asos"
        asos_report = materialize_asos_daily_bronze(
            local_paths["asos_root"],
            asos_stage,
            observation_date,
            station_ids,
        )
        if asos_report["output_file_count"] != EXPECTED_FILE_COUNTS["asos"]:
            raise RuntimeError("ASOS 날짜별 파일 수가 계약과 다릅니다.")
        if asos_report["row_count"] <= 0:
            raise RuntimeError(
                f"ASOS 날짜별 원본이 모두 비었습니다: {observation_date}"
            )

        short_d12_stage = stage_short_source(
            short_root,
            temporary / "short_d12",
            issue_datetime(issue_date, 8),
            (1, 2),
        )
        short_d3_stage = stage_short_source(
            short_root,
            temporary / "short_d3",
            issue_datetime(issue_date, 23),
            (3,),
        )
        if short_d12_stage["file_count"] != EXPECTED_FILE_COUNTS["short_d12"]:
            raise RuntimeError("08시 D+1~D+2 파일 수가 계약과 다릅니다.")
        if short_d3_stage["file_count"] != EXPECTED_FILE_COUNTS["short_d3"]:
            raise RuntimeError("23시 D+3 파일 수가 계약과 다릅니다.")

        validate_mid_source(mid_root, issue_date)
        sources = {
            "asos": asos_stage,
            "short_d12": Path(short_d12_stage["source"]),
            "short_d3": Path(short_d3_stage["source"]),
            "mid": local_paths["mid"],
        }
        uploaded = {}
        for component, source in sources.items():
            if existing[component] is not None:
                uploaded[component] = {
                    "status": "ALREADY_PUBLISHED",
                    "destination": destinations[component],
                    "file_count": existing[component],
                    "legacy_superset": (
                        existing[component] != EXPECTED_FILE_COUNTS[component]
                    ),
                }
                continue
            manifest = publish_path(
                source,
                destinations[component],
                client=client,
                hdfs_root=hdfs_root,
                verify_upload=verify_upload,
            )
            if manifest["file_count"] != EXPECTED_FILE_COUNTS[component]:
                raise RuntimeError(f"{component} HDFS 발행 파일 수가 계약과 다릅니다.")
            uploaded[component] = {
                "status": "PUBLISHED",
                "destination": manifest["destination"],
                "file_count": manifest["file_count"],
                "total_bytes": manifest["total_bytes"],
            }

    quality_report = {
        "status": "PASS",
        "schema_version": "weather_backfill_bronze_publish_v1",
        "issue_date": issue_date.isoformat(),
        "observation_date": observation_date.isoformat(),
        "components": uploaded,
        "asos_row_count": asos_report["row_count"],
        "asos_empty_station_count": asos_report["empty_station_count"],
        "validated_at": now_seoul_iso(),
    }
    quality_path = Path(quality_root) / f"issue={issue_date:%Y%m%d}" / "validation.json"
    write_json(quality_path, quality_report)
    publish_path(
        quality_path,
        str(
            PurePosixPath(hdfs_root).joinpath(
                "quality", "bronze", "weather_backfill", f"issue={issue_date:%Y%m%d}"
            )
        ),
        client=client,
        hdfs_root=hdfs_root,
        verify_upload=verify_upload,
    )
    return {
        "issue_date": issue_date.isoformat(),
        "status": "PUBLISHED",
        "components": uploaded,
        "quality_report": str(quality_path),
    }


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start-date", type=parse_iso_date, required=True)
    parser.add_argument("--end-date", type=parse_iso_date, required=True)
    parser.add_argument("--asos-root", type=Path, required=True)
    parser.add_argument("--short-root", type=Path, required=True)
    parser.add_argument("--mid-root", type=Path, required=True)
    parser.add_argument("--station-selection", type=Path, required=True)
    parser.add_argument("--staging-root", type=Path, required=True)
    parser.add_argument("--quality-root", type=Path, required=True)
    parser.add_argument("--status-report", type=Path, required=True)
    parser.add_argument("--max-days", type=int, default=7)
    parser.add_argument("--verify-upload", action="store_true")
    return parser.parse_args()


def main():
    configure_utf8_stdio()
    args = parse_args()
    if args.max_days <= 0:
        raise ValueError("max-days는 1 이상이어야 합니다.")
    settings = hdfs_settings_from_env()
    client = WebHdfsClient(settings["base_url"], user=settings["user"])
    station_ids = [
        str(row["station_id"]) for row in load_selected_stations(args.station_selection)
    ]
    results = []
    handled = 0
    for issue_date in iter_dates(args.start_date, args.end_date):
        destinations = component_destinations(issue_date, settings["hdfs_root"])
        if all(
            validate_existing_manifest(
                client,
                destination,
                EXPECTED_FILE_COUNTS[component],
                accepted_legacy_file_counts=accepted_legacy_file_counts(component),
            )
            is not None
            for component, destination in destinations.items()
        ):
            results.append(
                {
                    "issue_date": issue_date.isoformat(),
                    "status": "ALREADY_PUBLISHED",
                }
            )
            continue
        if handled >= args.max_days:
            results.append({"issue_date": issue_date.isoformat(), "status": "DEFERRED"})
            continue
        result = publish_day(
            issue_date,
            asos_root=args.asos_root,
            short_root=args.short_root,
            mid_root=args.mid_root,
            station_ids=station_ids,
            staging_root=args.staging_root,
            quality_root=args.quality_root,
            client=client,
            hdfs_root=settings["hdfs_root"],
            verify_upload=args.verify_upload,
        )
        results.append(result)
        if result["status"] == "PUBLISHED":
            handled += 1
            print("PUBLISHED weather issue:", issue_date.isoformat())
        elif result["status"] == "PENDING":
            print(
                "PENDING weather issue:",
                issue_date.isoformat(),
                result["missing_components"],
            )

    statuses = sorted({row["status"] for row in results})
    report = {
        "schema_version": "weather_backfill_publish_status_v1",
        "created_at": now_seoul_iso(),
        "start_date": args.start_date.isoformat(),
        "end_date": args.end_date.isoformat(),
        "max_days": args.max_days,
        "status_counts": {
            status: sum(row["status"] == status for row in results)
            for status in statuses
        },
        "days": results,
    }
    write_json(args.status_report, report)
    print("status counts:", report["status_counts"])
    print("report:", args.status_report.resolve())


if __name__ == "__main__":
    main()
