"""기상청 과거 단기예보 전국 격자를 발표시각별 Bronze로 수집한다."""

import argparse
import hashlib
import json
import math
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso, write_json
from mvp_pipeline.contracts import SHORT_FORECAST_BRONZE_VERSION
from mvp_pipeline.short_forecast_constants import (
    EXPECTED_VALUE_COUNT,
    GRID_HEIGHT,
    GRID_WIDTH,
    MISSING_VALUES,
    VALID_ISSUE_HOURS,
    VARIABLE_ORDER,
)

API_URL = "https://apihub.kma.go.kr/api/typ01/cgi-bin/url/nph-dfs_shrt_grd"
DEFAULT_OUTPUT_ROOT = Path("data/mvp/bronze/weather/short_forecast_grid")
SEOUL_TZ = timezone(timedelta(hours=9), name="Asia/Seoul")
MAX_REQUESTS_WITHOUT_CONFIRMATION = 300


class DailyQuotaExceeded(RuntimeError):
    """기상청 API 일일 호출 한도를 모두 사용했다."""


def parse_args():
    parser = argparse.ArgumentParser(description="과거 단기예보 전국 격자 Bronze 수집")
    parser.add_argument("--start-date", required=True, help="발표 시작일 YYYYMMDD")
    parser.add_argument("--end-date", required=True, help="발표 종료일 YYYYMMDD")
    parser.add_argument(
        "--issue-hour",
        required=True,
        type=int,
        choices=VALID_ISSUE_HOURS,
        help="매일 수집할 단기예보 발표시각",
    )
    parser.add_argument(
        "--horizons",
        nargs="+",
        type=int,
        default=[1, 2, 3],
        help="수집할 예보일 D+n, 기본값: 1 2 3",
    )
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--request-interval", type=float, default=0.15)
    parser.add_argument("--timeout-seconds", type=float, default=120.0)
    parser.add_argument("--max-attempts", type=int, default=3)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument(
        "--repair-incomplete-artifacts",
        action="store_true",
        help=(
            "중단 시 원본·메타데이터 한 쌍이 불완전하거나 해시가 맞지 않으면 "
            "해당 요청 파일만 제거한 뒤 다시 수집"
        ),
    )
    parser.add_argument(
        "--confirm-large-run",
        action="store_true",
        help="300건을 초과하는 API 요청 계획을 명시적으로 승인",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="API를 호출하거나 파일을 쓰지 않고 요청 계획만 확인",
    )
    parser.add_argument(
        "--wait-on-daily-limit",
        action="store_true",
        help="일일 호출 한도에 도달하면 다음 KST 자정 이후 자동 재개",
    )
    parser.add_argument(
        "--daily-limit-grace-seconds",
        type=float,
        default=300.0,
        help="다음 KST 자정 뒤 추가로 기다릴 안전시간(초)",
    )
    return parser.parse_args()


def parse_date_range(start_date, end_date):
    start = datetime.strptime(start_date, "%Y%m%d").date()
    end = datetime.strptime(end_date, "%Y%m%d").date()
    if start > end:
        raise ValueError("start-date는 end-date보다 늦을 수 없습니다.")
    return start, end


def iter_issue_times(start_date, end_date, issue_hour):
    current = start_date
    while current <= end_date:
        yield datetime(
            current.year,
            current.month,
            current.day,
            issue_hour,
            tzinfo=SEOUL_TZ,
        )
        current += timedelta(days=1)


def validate_horizons(horizons):
    normalized = sorted(set(horizons))
    if not normalized or any(horizon not in {1, 2, 3} for horizon in normalized):
        raise ValueError("단기예보 horizon은 1, 2, 3만 사용할 수 있습니다.")
    return normalized


def build_request_specs(issue_at, horizons=(1, 2, 3)):
    """하루당 D+1~D+3 각각 50건의 검증된 격자 요청을 만든다."""
    specs = []
    for horizon in validate_horizons(horizons):
        valid_date = issue_at.date() + timedelta(days=horizon)
        for hour in range(24):
            valid_at = datetime(
                valid_date.year,
                valid_date.month,
                valid_date.day,
                hour,
                tzinfo=SEOUL_TZ,
            )
            for variable in ("TMP", "PCP"):
                specs.append(
                    {
                        "issue_at": issue_at,
                        "valid_at": valid_at,
                        "horizon_day": horizon,
                        "variable": variable,
                    }
                )
        for variable, hour in (("TMN", 6), ("TMX", 15)):
            valid_at = datetime(
                valid_date.year,
                valid_date.month,
                valid_date.day,
                hour,
                tzinfo=SEOUL_TZ,
            )
            specs.append(
                {
                    "issue_at": issue_at,
                    "valid_at": valid_at,
                    "horizon_day": horizon,
                    "variable": variable,
                }
            )
    return sorted(
        specs,
        key=lambda spec: (
            spec["valid_at"],
            VARIABLE_ORDER[spec["variable"]],
        ),
    )


def decode_response(content):
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return content.decode("cp949")


def seconds_until_next_kst_day(now=None, grace_seconds=300.0):
    now = now or datetime.now(SEOUL_TZ)
    if now.tzinfo is None:
        now = now.replace(tzinfo=SEOUL_TZ)
    else:
        now = now.astimezone(SEOUL_TZ)
    tomorrow = now.date() + timedelta(days=1)
    reset = datetime(
        tomorrow.year,
        tomorrow.month,
        tomorrow.day,
        tzinfo=SEOUL_TZ,
    )
    return max(0.0, (reset - now).total_seconds()) + float(grace_seconds)


def parse_grid_bytes(content, variable, expected_count=EXPECTED_VALUE_COUNT):
    text = decode_response(content)
    tokens = [token for token in re.split(r"[\s,]+", text.strip()) if token]
    try:
        values = [float(token) for token in tokens]
    except ValueError as error:
        raise RuntimeError(
            f"{variable} 응답이 숫자 격자가 아닙니다: {text[:300]!r}"
        ) from error
    if len(values) != expected_count:
        raise RuntimeError(
            "전국 단기예보 격자 개수가 맞지 않습니다: "
            f"expected={expected_count}, actual={len(values)}"
        )
    if any(not math.isfinite(value) for value in values):
        raise RuntimeError(f"{variable} 격자에 유한수가 아닌 값이 있습니다.")

    missing_values = MISSING_VALUES[variable]
    valid_values = [value for value in values if value not in missing_values]
    if variable == "PCP" and any(value < 0 for value in valid_values):
        raise RuntimeError("PCP 격자에 결측 표식 외의 음수 강수량이 있습니다.")
    return {
        "received_value_count": len(values),
        "missing_value_count": len(values) - len(valid_values),
        "valid_value_count": len(valid_values),
        "valid_minimum": min(valid_values) if valid_values else None,
        "valid_maximum": max(valid_values) if valid_values else None,
    }


def artifact_paths(output_root, spec):
    issue_text = spec["issue_at"].strftime("%Y%m%d%H")
    valid_date_text = spec["valid_at"].strftime("%Y%m%d")
    valid_time_text = spec["valid_at"].strftime("%Y%m%d%H")
    directory = (
        Path(output_root) / f"issue={issue_text}" / f"valid_date={valid_date_text}"
    )
    stem = f"tmef={valid_time_text}_variable={spec['variable']}"
    return directory / f"{stem}.txt", directory / f"{stem}.metadata.json"


def sha256_bytes(content):
    return hashlib.sha256(content).hexdigest()


def completed_artifact(raw_path, metadata_path, spec):
    if not raw_path.exists() or not metadata_path.exists():
        return False
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        content = raw_path.read_bytes()
    except (OSError, json.JSONDecodeError):
        return False
    return all(
        (
            metadata.get("bronze_version") == SHORT_FORECAST_BRONZE_VERSION,
            metadata.get("tmfc") == spec["issue_at"].strftime("%Y%m%d%H"),
            metadata.get("tmef") == spec["valid_at"].strftime("%Y%m%d%H"),
            metadata.get("variable") == spec["variable"],
            metadata.get("received_value_count") == EXPECTED_VALUE_COUNT,
            metadata.get("response_sha256") == sha256_bytes(content),
        )
    )


def remove_artifact_pair(raw_path, metadata_path):
    """중단되거나 손상된 한 요청의 원본·메타데이터만 제거한다."""
    raw_path.unlink(missing_ok=True)
    metadata_path.unlink(missing_ok=True)


def write_bytes_atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_bytes(content)
    temporary_path.replace(path)


def fetch_grid(session, api_key, spec, timeout_seconds, max_attempts):
    tmfc = spec["issue_at"].strftime("%Y%m%d%H")
    tmef = spec["valid_at"].strftime("%Y%m%d%H")
    params = {
        "tmfc": tmfc,
        "tmef": tmef,
        "vars": spec["variable"],
        "authKey": api_key,
    }
    last_error = None
    for attempt in range(1, max_attempts + 1):
        try:
            response = session.get(
                API_URL,
                params=params,
                timeout=(10, timeout_seconds),
            )
            if response.status_code != 200:
                preview = decode_response(response.content)[:300]
                if response.status_code == 403 and "일일 최대 호출" in preview:
                    raise DailyQuotaExceeded("기상청 API 일일 호출 한도 초과")
                raise RuntimeError(f"HTTP {response.status_code}: {preview!r}")
            summary = parse_grid_bytes(response.content, spec["variable"])
            return response.content, summary, attempt
        except DailyQuotaExceeded:
            raise
        except (requests.RequestException, RuntimeError, UnicodeDecodeError) as error:
            last_error = error
            if attempt < max_attempts:
                time.sleep(attempt * 2)
    raise RuntimeError(
        "단기예보 격자 요청이 반복 실패했습니다: "
        f"tmfc={tmfc}, tmef={tmef}, variable={spec['variable']}, "
        f"error={last_error}"
    )


def build_metadata(spec, content, summary, attempt_count):
    return {
        "bronze_version": SHORT_FORECAST_BRONZE_VERSION,
        "source_system": "KMA_API_HUB_SHORT_FORECAST_GRID",
        "api_endpoint": API_URL,
        "tmfc": spec["issue_at"].strftime("%Y%m%d%H"),
        "tmef": spec["valid_at"].strftime("%Y%m%d%H"),
        "forecast_issued_at": spec["issue_at"].isoformat(),
        "forecast_valid_at": spec["valid_at"].isoformat(),
        "horizon_day": spec["horizon_day"],
        "variable": spec["variable"],
        "grid_width": GRID_WIDTH,
        "grid_height": GRID_HEIGHT,
        **summary,
        "response_byte_size": len(content),
        "response_sha256": sha256_bytes(content),
        "api_request_attempt_count": attempt_count,
        "collected_at": now_seoul_iso(),
        "timezone": "Asia/Seoul",
    }


def validate_execution_plan(request_count, confirm_large_run, dry_run):
    if (
        request_count > MAX_REQUESTS_WITHOUT_CONFIRMATION
        and not confirm_large_run
        and not dry_run
    ):
        raise RuntimeError(
            f"API 요청 계획이 {request_count}건입니다. 대량 실행은 "
            "--confirm-large-run을 명시해야 합니다."
        )


def collect_issue(session, api_key, issue_at, specs, args):
    saved = 0
    skipped = 0
    api_requests = 0
    issue_text = issue_at.strftime("%Y%m%d%H")
    for index, spec in enumerate(specs, start=1):
        raw_path, metadata_path = artifact_paths(args.output_root, spec)
        print(
            f"[{index}/{len(specs)}] issue={issue_text} "
            f"valid={spec['valid_at'].strftime('%Y%m%d%H')} "
            f"variable={spec['variable']}"
        )
        if not args.overwrite and completed_artifact(raw_path, metadata_path, spec):
            skipped += 1
            print("  SKIP: 해시까지 검증된 Bronze가 이미 있습니다.")
            continue
        if (
            not args.overwrite
            and (raw_path.exists() or metadata_path.exists())
            and not completed_artifact(raw_path, metadata_path, spec)
        ):
            if not args.repair_incomplete_artifacts:
                raise RuntimeError(
                    "기존 Bronze와 메타데이터가 불일치합니다. 확인 후 "
                    "--repair-incomplete-artifacts 또는 --overwrite를 사용하세요: "
                    f"{raw_path}"
                )
            remove_artifact_pair(raw_path, metadata_path)
            print("  REPAIR: 불완전한 요청 파일만 제거하고 다시 수집합니다.")

        content, summary, attempt_count = fetch_grid(
            session,
            api_key,
            spec,
            args.timeout_seconds,
            args.max_attempts,
        )
        metadata = build_metadata(spec, content, summary, attempt_count)
        write_bytes_atomic(raw_path, content)
        write_json(metadata_path, metadata)
        saved += 1
        api_requests += attempt_count
        print(
            "  SAVED:",
            f"values={summary['received_value_count']}",
            f"missing={summary['missing_value_count']}",
            raw_path,
        )
        if args.request_interval > 0 and index < len(specs):
            time.sleep(args.request_interval)

    manifest_path = Path(args.output_root) / f"issue={issue_text}" / "manifest.json"
    write_json(
        manifest_path,
        {
            "status": "PASS",
            "bronze_version": SHORT_FORECAST_BRONZE_VERSION,
            "tmfc": issue_text,
            "forecast_issued_at": issue_at.isoformat(),
            "expected_request_count": len(specs),
            "saved_request_count": saved,
            "skipped_request_count": skipped,
            "api_request_attempt_count": api_requests,
            "horizons": sorted({spec["horizon_day"] for spec in specs}),
            "variables": sorted({spec["variable"] for spec in specs}),
            "completed_at": now_seoul_iso(),
        },
    )
    return saved, skipped, api_requests


def main():
    configure_utf8_stdio()
    args = parse_args()
    start_date, end_date = parse_date_range(args.start_date, args.end_date)
    horizons = validate_horizons(args.horizons)
    if args.request_interval < 0:
        raise ValueError("request-interval은 0 이상이어야 합니다.")
    if args.timeout_seconds <= 0 or args.max_attempts <= 0:
        raise ValueError("timeout-seconds와 max-attempts는 0보다 커야 합니다.")
    if args.daily_limit_grace_seconds < 0:
        raise ValueError("daily-limit-grace-seconds는 0 이상이어야 합니다.")

    issues = list(iter_issue_times(start_date, end_date, args.issue_hour))
    plans = [(issue, build_request_specs(issue, horizons)) for issue in issues]
    request_count = sum(len(specs) for _, specs in plans)
    validate_execution_plan(request_count, args.confirm_large_run, args.dry_run)

    print("과거 단기예보 전국 격자 Bronze 수집")
    print("issue date range:", args.start_date, "~", args.end_date)
    print("issue hour:", f"{args.issue_hour:02d}")
    print("issue count:", len(issues))
    print("horizons:", horizons)
    print("planned request count:", request_count)
    print("output root:", args.output_root.resolve())
    if args.dry_run:
        print("DRY RUN: API 호출과 파일 저장을 수행하지 않았습니다.")
        return

    api_key = os.getenv("KMA_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "KMA_API_KEY가 없습니다. Docker 실행 시 data-infra/.env를 연결하세요."
        )

    session = requests.Session()
    saved = 0
    skipped = 0
    api_requests = 0
    for issue_index, (issue_at, specs) in enumerate(plans, start=1):
        print()
        print(f"ISSUE [{issue_index}/{len(plans)}]: {issue_at.isoformat()}")
        while True:
            try:
                result = collect_issue(session, api_key, issue_at, specs, args)
                break
            except DailyQuotaExceeded:
                if not args.wait_on_daily_limit:
                    raise
                wait_seconds = seconds_until_next_kst_day(
                    grace_seconds=args.daily_limit_grace_seconds
                )
                print(
                    "DAILY LIMIT:",
                    f"{wait_seconds:.0f}초 뒤 같은 발표시각부터 자동 재개합니다.",
                )
                time.sleep(wait_seconds)
        saved += result[0]
        skipped += result[1]
        api_requests += result[2]

    print()
    print("=" * 60)
    print("단기예보 Bronze 수집 결과")
    print("expected requests:", request_count)
    print("saved requests:", saved)
    print("skipped requests:", skipped)
    print("API request attempts:", api_requests)
    print("PASS: 발표시각별 D+1~D+3 전국 격자 Bronze 수집을 완료했습니다.")


if __name__ == "__main__":
    main()
