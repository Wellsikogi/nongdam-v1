"""Publish validated, compact weather history Silver/Gold layers to HDFS."""

import argparse
import json
from pathlib import Path

from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso, write_json
from mvp_pipeline.hdfs_storage import (
    WebHdfsClient,
    hdfs_settings_from_env,
    publish_path,
)


def parse_args():
    settings = hdfs_settings_from_env()
    parser = argparse.ArgumentParser(
        description="검증된 3년 날씨 Silver·Gold를 HDFS history 영역에 발행"
    )
    parser.add_argument("--data-root", type=Path, default=Path("data/mvp"))
    parser.add_argument("--hdfs-web-url", default=settings["base_url"])
    parser.add_argument("--hdfs-root", default=settings["hdfs_root"])
    parser.add_argument("--hdfs-user", default=settings["user"])
    parser.add_argument("--no-verify", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def artifact_plan(data_root: Path, hdfs_root: str):
    root = hdfs_root.rstrip("/")
    return [
        {
            "name": "asos_station_daily_silver",
            "source": data_root / "silver/weather/asos_station_daily",
            "destination": f"{root}/silver/weather/history/asos_station_daily",
        },
        {
            "name": "short_forecast_d12_silver",
            "source": data_root / "silver/short_forecast_daily_grid_d12_08",
            "destination": f"{root}/silver/weather/history/short_forecast_d12_08",
        },
        {
            "name": "short_forecast_d3_silver",
            "source": data_root / "silver/short_forecast_daily_grid_d3_23",
            "destination": f"{root}/silver/weather/history/short_forecast_d3_23",
        },
        {
            "name": "mid_forecast_d47_silver",
            "source": data_root / "silver/mid_forecast_regional_d4_d7",
            "destination": f"{root}/silver/weather/history/mid_forecast_d4_d7",
        },
        {
            "name": "regional_weather_observed_gold",
            "source": data_root / "gold/regional_weather_daily",
            "destination": f"{root}/gold/weather/history/observed",
        },
        {
            "name": "regional_weather_forecast_gold",
            "source": data_root / "gold/regional_weather_forecast_v3",
            "destination": f"{root}/gold/weather/history/forecast",
        },
    ]


def quality_plan(data_root: Path):
    quality = data_root / "quality"
    return [
        quality / "asos_silver_validation.json",
        quality / "regional_weather_daily_gold_validation.json",
        quality / "weather_history_silver_reuse.json",
        quality / "short_forecast_daily_grid_d3_23.json",
        quality / "regional_weather_forecast_gold_v3.json",
    ]


def validate_inputs(artifacts, quality_reports):
    missing = [str(row["source"]) for row in artifacts if not row["source"].exists()]
    missing.extend(str(path) for path in quality_reports if not path.is_file())
    if missing:
        raise RuntimeError(f"날씨 이력 발행 입력이 없습니다: {missing}")

    failed = []
    reports = []
    for path in quality_reports:
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise RuntimeError(
                f"품질보고서를 읽을 수 없습니다: {path}: {error}"
            ) from error
        reports.append({"path": str(path), "status": report.get("status")})
        if report.get("status") != "PASS":
            failed.append(str(path))
    if failed:
        raise RuntimeError(f"PASS가 아닌 날씨 이력 품질보고서가 있습니다: {failed}")
    return reports


def main():
    configure_utf8_stdio()
    args = parse_args()
    artifacts = artifact_plan(args.data_root, args.hdfs_root)
    quality_reports = quality_plan(args.data_root)
    reports = validate_inputs(artifacts, quality_reports)
    client = WebHdfsClient(args.hdfs_web_url, user=args.hdfs_user)

    published = []
    for artifact in artifacts:
        manifest = publish_path(
            artifact["source"],
            artifact["destination"],
            client=client,
            hdfs_root=args.hdfs_root,
            dry_run=args.dry_run,
            verify_upload=not args.no_verify,
        )
        published.append(
            {
                "name": artifact["name"],
                "source": str(artifact["source"]),
                "destination": manifest["destination"],
                "file_count": manifest["file_count"],
                "total_bytes": manifest["total_bytes"],
                "verified_file_count": manifest["verified_file_count"],
            }
        )

    summary = {
        "status": "PASS",
        "schema_version": "weather_history_hdfs_publish_v1",
        "created_at": now_seoul_iso(),
        "dry_run": args.dry_run,
        "verification_enabled": not args.no_verify and not args.dry_run,
        "quality_reports": reports,
        "artifacts": published,
        "artifact_count": len(published),
        "total_file_count": sum(row["file_count"] for row in published),
        "total_bytes": sum(row["total_bytes"] for row in published),
    }
    summary_path = args.data_root / "quality/weather_history_hdfs_publish.json"
    write_json(summary_path, summary)
    if not args.dry_run:
        publish_path(
            summary_path,
            f"{args.hdfs_root.rstrip('/')}/quality/weather/history",
            client=client,
            hdfs_root=args.hdfs_root,
            verify_upload=not args.no_verify,
        )

    print("weather history HDFS publish")
    print("artifact count:", summary["artifact_count"])
    print("file count:", summary["total_file_count"])
    print("bytes:", summary["total_bytes"])
    print("report:", summary_path)
    print("DRY RUN" if args.dry_run else "PASS: 날씨 이력 Silver·Gold를 발행했습니다.")


if __name__ == "__main__":
    main()
