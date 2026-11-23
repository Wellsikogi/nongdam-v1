"""날짜 구간의 raw 원본을 수집해 출처별 하루 파일 하나로 묶는다.

Airflow 없이도 실행할 수 있어 공백 기간 수집과 운영 DAG가 같은 흐름을 쓴다.
Silver·Gold 전처리와 HDFS 적재는 하지 않는다.

- wholesale_price, auction, asos: 날짜는 관측일(조사일·정산일)
- short_forecast, mid_forecast: 날짜는 예보 발표일
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import traceback
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from mvp_pipeline.auction_calendar import is_auction_trading_day
from mvp_pipeline.common import (
    SEOUL_TZ,
    configure_utf8_stdio,
    now_seoul_iso,
    write_json,
)
from mvp_pipeline.price_calendar import is_price_survey_day
from mvp_pipeline.raw_bundle import (
    SOURCES,
    bundle_archive,
    bundle_jsonl,
    daily_paths,
    is_unit_complete,
    unit_label,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW_ROOT = PROJECT_ROOT / "data" / "raw"
# 운영 계약: 08시 발표는 D+1·D+2, 23시 발표는 D+3만 받는다.
SHORT_FORECAST_PARTS = {"08": (8, ("1", "2")), "23": (23, ("3",))}
MID_FORECAST_ISSUE_HOUR = 6
# 관측일 기준 출처는 하루가 끝난 뒤에야 확정되므로 오늘 이전 날짜만 받는다.
OBSERVATION_SOURCES = ("wholesale_price", "auction", "asos")


@dataclass
class Context:
    raw_root: Path
    config_root: Path
    reference_root: Path
    env: dict = field(default_factory=dict)
    auction_interval: str = "0.20"
    forecast_interval: str = "0.30"
    keep_staging: bool = False


def load_env_file(path):
    values = {}
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def iter_days(start, end):
    if start > end:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def issue_datetime(source, day, part):
    hour = (
        SHORT_FORECAST_PARTS[part][0]
        if source == "short_forecast"
        else MID_FORECAST_ISSUE_HOUR
    )
    return datetime(day.year, day.month, day.day, hour, tzinfo=SEOUL_TZ)


def plan_units(source, start, end, short_parts=tuple(SHORT_FORECAST_PARTS), now=None):
    now = now or datetime.now(SEOUL_TZ)
    if source in OBSERVATION_SOURCES:
        end = min(end, now.date() - timedelta(days=1))
    if start > end:
        return []
    units = []
    for day in iter_days(start, end):
        if source == "wholesale_price" and not is_price_survey_day(day):
            continue
        if source == "auction" and not is_auction_trading_day(day):
            continue
        if source == "short_forecast":
            units.extend(
                (day, part)
                for part in short_parts
                if issue_datetime(source, day, part) <= now
            )
        elif source == "mid_forecast":
            if issue_datetime(source, day, None) <= now:
                units.append((day, None))
        else:
            units.append((day, None))
    return units


def run_module(ctx, module, *arguments):
    subprocess.run(
        [sys.executable, "-m", module, *map(str, arguments)],
        cwd=PROJECT_ROOT,
        env=ctx.env,
        check=True,
    )


def staging_root(ctx, source):
    return ctx.raw_root / "_staging" / source


def auction_partition_count(ctx):
    from mvp_pipeline.reference_data import (
        load_auction_collection_scope,
        load_auction_market_master,
    )

    markets = load_auction_market_master(ctx.config_root / "auction_market_master.csv")
    collections = load_auction_collection_scope(
        ctx.config_root / "auction_collection_scope.csv",
        item_scope_path=ctx.config_root / "operational_item_scope.csv",
    )
    return len(markets) * len(collections)


def asos_station_count(ctx):
    from mvp_pipeline.collect_asos_history import load_selected_stations

    return len(
        load_selected_stations(ctx.reference_root / "asos_station_selection.csv")
    )


def read_collector_manifest(path, expected_txt_key, txt_dir):
    if not path.is_file():
        raise RuntimeError(f"수집기 manifest가 없습니다: {path}")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("status") != "PASS":
        raise RuntimeError(f"수집기 manifest가 PASS가 아닙니다: {path}")
    expected = manifest.get(expected_txt_key)
    actual = len(list(txt_dir.rglob("*.txt")))
    if expected != actual:
        raise RuntimeError(
            f"원본 txt 수가 수집기 기록과 다릅니다: expected={expected} actual={actual}"
        )
    return manifest


def collect_unit(ctx, source, day, part):
    """수집기를 실행하고, 묶을 staging 위치와 묶기 옵션을 돌려준다."""
    compact = day.strftime("%Y%m%d")
    base = staging_root(ctx, source)
    unit = {"date": day.isoformat(), "part": part}

    if source == "wholesale_price":
        relative = f"date={day}"
        output = base / relative / "prices.json"
        if not output.is_file():
            run_module(
                ctx,
                "mvp_pipeline.collect_prices",
                "--start-date",
                compact,
                "--end-date",
                compact,
                "--sources",
                "wholesale",
                "--operational-item-config",
                ctx.config_root / "operational_item_scope.csv",
                "--output",
                output,
            )
        return base, [relative], {"unit": unit, "expected_file_count": 1}

    if source == "auction":
        relative = f"year={day:%Y}/month={day:%m}/date={day}"
        run_module(
            ctx,
            "mvp_pipeline.collect_auction_month",
            "--start-date",
            day.isoformat(),
            "--end-date",
            day.isoformat(),
            "--market-config",
            ctx.config_root / "auction_market_master.csv",
            "--collection-config",
            ctx.config_root / "auction_collection_scope.csv",
            "--operational-item-config",
            ctx.config_root / "operational_item_scope.csv",
            "--request-interval",
            ctx.auction_interval,
            "--output-root",
            base,
        )
        return (
            base,
            [relative],
            {
                "unit": unit,
                "expected_file_count": auction_partition_count(ctx),
            },
        )

    if source == "asos":
        relative = f"date={day}"
        report = base / relative / "_validation_report.json"
        run_module(
            ctx,
            "mvp_pipeline.collect_asos_history",
            "--start-date",
            compact,
            "--end-date",
            compact,
            "--station-selection",
            ctx.reference_root / "asos_station_selection.csv",
            "--output-root",
            base / relative,
            "--validation-report",
            report,
        )
        return (
            base,
            [relative],
            {
                "unit": unit,
                "expected_file_count": asos_station_count(ctx),
                "attachments": {"validation_report": report},
            },
        )

    if source == "short_forecast":
        hour, horizons = SHORT_FORECAST_PARTS[part]
        relative = f"issue={compact}{hour:02d}"
        run_module(
            ctx,
            "mvp_pipeline.collect_short_forecast_grid_history",
            "--start-date",
            compact,
            "--end-date",
            compact,
            "--issue-hour",
            hour,
            "--horizons",
            *horizons,
            "--request-interval",
            ctx.forecast_interval,
            "--repair-incomplete-artifacts",
            "--output-root",
            base,
        )
        read_collector_manifest(
            base / relative / "manifest.json", "expected_request_count", base / relative
        )
        return (
            base,
            [relative],
            {
                "unit": unit,
                "required_files": [f"{relative}/manifest.json"],
            },
        )

    if source == "mid_forecast":
        relative = f"issue={compact}{MID_FORECAST_ISSUE_HOUR:02d}"
        run_module(
            ctx,
            "mvp_pipeline.collect_mid_forecast_history",
            "--start-date",
            compact,
            "--end-date",
            compact,
            "--issue-hour",
            MID_FORECAST_ISSUE_HOUR,
            "--request-interval",
            ctx.forecast_interval,
            "--output-root",
            base,
        )
        read_collector_manifest(
            base / relative / "manifest.json", "expected_source_count", base / relative
        )
        # 예보구역 기준표는 staging에 계속 두고, 해시만 하루 manifest에 남긴다.
        attachments = {}
        region_metadata = base / "reference" / "mid_forecast_regions.metadata.json"
        if region_metadata.is_file():
            attachments["region_reference_metadata"] = region_metadata
        return (
            base,
            [relative],
            {
                "unit": unit,
                "required_files": [f"{relative}/manifest.json"],
                "attachments": attachments,
            },
        )

    raise ValueError(f"지원하지 않는 raw 출처입니다: {source}")


def process_unit(ctx, source, day, part):
    base, include, options = collect_unit(ctx, source, day, part)
    data_path, manifest_path = daily_paths(ctx.raw_root, source, day, part)
    if source in ("short_forecast", "mid_forecast"):
        manifest = bundle_archive(
            source, base, include, data_path, manifest_path, **options
        )
    else:
        manifest = bundle_jsonl(
            source, base, include, data_path, manifest_path, **options
        )
    if not ctx.keep_staging:
        for relative in include:
            shutil.rmtree(base / relative)
    return manifest


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="raw 원본 수집 후 하루 파일로 묶기")
    parser.add_argument("--start-date", required=True, type=date.fromisoformat)
    parser.add_argument("--end-date", required=True, type=date.fromisoformat)
    parser.add_argument("--sources", nargs="+", choices=SOURCES, default=list(SOURCES))
    parser.add_argument(
        "--short-forecast-parts",
        nargs="+",
        choices=tuple(SHORT_FORECAST_PARTS),
        default=list(SHORT_FORECAST_PARTS),
    )
    parser.add_argument(
        "--raw-root",
        type=Path,
        default=Path(os.getenv("NONGDAM_RAW_ROOT", DEFAULT_RAW_ROOT)),
    )
    parser.add_argument("--config-root", type=Path, default=PROJECT_ROOT / "config")
    parser.add_argument(
        "--reference-root",
        type=Path,
        default=PROJECT_ROOT / "data" / "mvp" / "reference",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        help="API 키를 읽을 .env. 이미 설정된 환경변수는 덮어쓰지 않는다",
    )
    parser.add_argument("--keep-staging", action="store_true")
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="한 날짜가 실패해도 같은 출처의 다음 날짜를 계속 수집",
    )
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def main(argv=None):
    configure_utf8_stdio()
    args = parse_args(argv)
    env = dict(os.environ)
    if args.env_file:
        for key, value in load_env_file(args.env_file).items():
            env.setdefault(key, value)
    ctx = Context(
        raw_root=args.raw_root.resolve(),
        config_root=args.config_root.resolve(),
        reference_root=args.reference_root.resolve(),
        env=env,
        auction_interval=env.get("AUCTION_REQUEST_INTERVAL", "0.20"),
        forecast_interval=env.get("FORECAST_REQUEST_INTERVAL", "0.30"),
        keep_staging=args.keep_staging,
    )

    results = []
    for source in args.sources:
        units = plan_units(
            source, args.start_date, args.end_date, tuple(args.short_forecast_parts)
        )
        print(f"== {source}: {len(units)} units")
        for day, part in units:
            label = unit_label(day, part)
            if is_unit_complete(ctx.raw_root, source, day, part):
                results.append({"source": source, "unit": label, "status": "SKIP"})
                print("SKIP:", source, label)
                continue
            if args.dry_run:
                results.append({"source": source, "unit": label, "status": "PLANNED"})
                print("PLAN:", source, label)
                continue
            try:
                manifest = process_unit(ctx, source, day, part)
            except Exception as error:  # noqa: BLE001 - 실패 내용을 보고서에 남긴다
                traceback.print_exc()
                results.append(
                    {
                        "source": source,
                        "unit": label,
                        "status": "FAIL",
                        "error": str(error),
                    }
                )
                print("FAIL:", source, label, error)
                if not args.continue_on_error:
                    print(
                        "STOP:",
                        source,
                        "의 나머지 날짜는 다음 실행에서 이어서 받습니다.",
                    )
                    break
                continue
            results.append(
                {
                    "source": source,
                    "unit": label,
                    "status": "PASS",
                    "rows": manifest.get("row_count"),
                    "source_files": manifest["source_file_count"],
                    "source_bytes": manifest["source_bytes"],
                    "data_bytes": manifest["data_bytes"],
                }
            )
            print(
                "PASS:",
                source,
                label,
                f"files={manifest['source_file_count']}",
                f"{manifest['source_bytes']}B -> {manifest['data_bytes']}B",
            )

    report_path = (
        ctx.raw_root
        / "_reports"
        / f"collect_raw_range_{now_seoul_iso().replace(':', '')}.json"
    )
    if not args.dry_run:
        write_json(
            report_path,
            {
                "start_date": args.start_date.isoformat(),
                "end_date": args.end_date.isoformat(),
                "sources": args.sources,
                "results": results,
            },
        )
        print("report:", report_path)
    if any(result["status"] == "FAIL" for result in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
