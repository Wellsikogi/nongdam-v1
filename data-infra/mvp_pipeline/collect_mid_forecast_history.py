"""기상청 과거 중기기온·중기육상예보를 발표시각별 Bronze로 수집한다."""

import argparse
import hashlib
import json
import math
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso, write_json
from mvp_pipeline.contracts import MID_FORECAST_BRONZE_VERSION

API_BASE_URL = "https://apihub.kma.go.kr/api/typ01/url"
REGION_ENDPOINT = "fct_medm_reg.php"
DEFAULT_OUTPUT_ROOT = Path("data/mvp/bronze/weather/mid_forecast")
SOURCE_ENCODING = "euc-kr"
SEOUL_TZ = timezone(timedelta(hours=9), name="Asia/Seoul")
VALID_ISSUE_HOURS = (6, 18)
MAX_REQUESTS_WITHOUT_CONFIRMATION = 300

SOURCES = {
    "mid_temperature": {
        "endpoint": "fct_afs_wc.php",
        "required_headers": {"REG_ID", "TM_FC", "TM_EF", "MIN", "MAX"},
    },
    "mid_land": {
        "endpoint": "fct_afs_wl.php",
        "required_headers": {"REG_ID", "TM_FC", "TM_EF", "WF", "RN_ST"},
    },
}


def parse_args():
    parser = argparse.ArgumentParser(
        description="과거 중기기온·중기육상예보 전체 권역 Bronze 수집"
    )
    parser.add_argument("--start-date", required=True, help="발표 시작일 YYYYMMDD")
    parser.add_argument("--end-date", required=True, help="발표 종료일 YYYYMMDD")
    parser.add_argument(
        "--issue-hour",
        required=True,
        type=int,
        choices=VALID_ISSUE_HOURS,
        help="매일 수집할 중기예보 발표시각",
    )
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--request-interval", type=float, default=0.30)
    parser.add_argument("--timeout-seconds", type=float, default=120.0)
    parser.add_argument("--max-attempts", type=int, default=3)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument(
        "--confirm-large-run",
        action="store_true",
        help="300건을 초과하는 API 요청 계획을 명시적으로 승인",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="API 호출과 파일 저장 없이 요청 계획만 확인",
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


def build_request_specs(issue_at):
    return [
        {
            "source": source,
            "endpoint": config["endpoint"],
            "issue_at": issue_at,
        }
        for source, config in SOURCES.items()
    ]


def decode_response(content):
    return content.decode(SOURCE_ENCODING, errors="strict")


def data_lines(text):
    return [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def parse_row_datetime(value):
    try:
        return datetime.strptime(value, "%Y%m%d%H%M")
    except ValueError as error:
        raise RuntimeError(f"중기예보 날짜 형식이 잘못됐습니다: {value!r}") from error


def parse_finite_number(value, field_name):
    try:
        number = float(value)
    except ValueError as error:
        raise RuntimeError(f"{field_name} 값이 숫자가 아닙니다: {value!r}") from error
    if not math.isfinite(number):
        raise RuntimeError(f"{field_name} 값이 유한수가 아닙니다: {value!r}")
    return number


def validate_temperature_rows(rows, issue_at):
    issue_text = issue_at.strftime("%Y%m%d%H00")
    coverage = {}
    target_count = 0
    for row in rows:
        columns = [column.strip() for column in row.split(",")]
        if len(columns) < 8 or columns[1] != issue_text:
            continue
        valid_at = parse_row_datetime(columns[2])
        horizon = (valid_at.date() - issue_at.date()).days
        if horizon not in {4, 5, 6, 7}:
            continue
        parse_finite_number(columns[6], "MIN")
        parse_finite_number(columns[7], "MAX")
        coverage.setdefault(columns[0], set()).add(horizon)
        target_count += 1

    if not coverage:
        raise RuntimeError("D+4~D+7 중기기온 행이 없습니다.")
    incomplete = {
        region: sorted({4, 5, 6, 7} - horizons)
        for region, horizons in coverage.items()
        if horizons != {4, 5, 6, 7}
    }
    if incomplete:
        raise RuntimeError(f"중기기온 권역별 예보일이 불완전합니다: {incomplete}")
    return len(coverage), target_count


def validate_land_rows(rows, issue_at):
    issue_text = issue_at.strftime("%Y%m%d%H00")
    expected_slots = {(day, hour) for day in range(4, 8) for hour in (0, 12)}
    coverage = {}
    target_count = 0
    for row in rows:
        columns = [column.strip() for column in row.split(",")]
        if len(columns) < 11 or columns[1] != issue_text:
            continue
        valid_at = parse_row_datetime(columns[2])
        horizon = (valid_at.date() - issue_at.date()).days
        slot = (horizon, valid_at.hour)
        if slot not in expected_slots:
            continue
        if not columns[9]:
            raise RuntimeError("중기육상예보 날씨 값이 비어 있습니다.")
        rain_probability = parse_finite_number(columns[10], "RN_ST")
        if not 0 <= rain_probability <= 100:
            raise RuntimeError(
                f"중기육상예보 강수확률 범위를 벗어났습니다: {rain_probability}"
            )
        coverage.setdefault(columns[0], set()).add(slot)
        target_count += 1

    if not coverage:
        raise RuntimeError("D+4~D+7 중기육상예보 행이 없습니다.")
    incomplete = {
        region: sorted(expected_slots - slots)
        for region, slots in coverage.items()
        if slots != expected_slots
    }
    if incomplete:
        raise RuntimeError(f"중기육상 권역별 예보시각이 불완전합니다: {incomplete}")
    return len(coverage), target_count


def validate_forecast_bytes(content, source, issue_at):
    text = decode_response(content)
    missing_headers = SOURCES[source]["required_headers"] - set(text.split())
    # 원문 도움말은 쉼표·공백 표현이 섞일 수 있어 문자열 포함도 함께 검사한다.
    missing_headers = {field for field in missing_headers if field not in text}
    if missing_headers:
        raise RuntimeError(f"{source} 필수 헤더가 없습니다: {sorted(missing_headers)}")
    rows = data_lines(text)
    if source == "mid_temperature":
        region_count, target_count = validate_temperature_rows(rows, issue_at)
    else:
        region_count, target_count = validate_land_rows(rows, issue_at)
    return {
        "data_line_count": len(rows),
        "target_d4_d7_row_count": target_count,
        "forecast_region_count": region_count,
    }


def validate_region_bytes(content):
    text = decode_response(content)
    missing_headers = {field for field in {"REG_ID", "REG_NAME"} if field not in text}
    rows = data_lines(text)
    if missing_headers or not rows:
        raise RuntimeError(
            "중기 예보구역 원문이 불완전합니다: "
            f"missing_headers={sorted(missing_headers)}, rows={len(rows)}"
        )
    return {"data_line_count": len(rows)}


def sha256_bytes(content):
    return hashlib.sha256(content).hexdigest()


def artifact_paths(output_root, spec):
    issue_text = spec["issue_at"].strftime("%Y%m%d%H")
    directory = Path(output_root) / f"issue={issue_text}"
    stem = spec["source"]
    return directory / f"{stem}_raw.txt", directory / f"{stem}.metadata.json"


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
            metadata.get("bronze_version") == MID_FORECAST_BRONZE_VERSION,
            metadata.get("tmfc") == spec["issue_at"].strftime("%Y%m%d%H"),
            metadata.get("source") == spec["source"],
            metadata.get("response_sha256") == sha256_bytes(content),
        )
    )


def write_bytes_atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_bytes(content)
    temporary_path.replace(path)


def request_with_retry(session, url, params, timeout_seconds, max_attempts):
    last_error = None
    for attempt in range(1, max_attempts + 1):
        try:
            response = session.get(url, params=params, timeout=(10, timeout_seconds))
            if response.status_code != 200:
                preview = response.content[:300].decode(
                    SOURCE_ENCODING, errors="replace"
                )
                raise RuntimeError(f"HTTP {response.status_code}: {preview!r}")
            return response.content, attempt
        except (requests.RequestException, RuntimeError) as error:
            last_error = error
            if attempt < max_attempts:
                time.sleep(attempt * 2)
    raise RuntimeError(f"기상청 중기예보 요청이 반복 실패했습니다: {last_error}")


def fetch_forecast(session, api_key, spec, timeout_seconds, max_attempts):
    tmfc = spec["issue_at"].strftime("%Y%m%d%H")
    url = f"{API_BASE_URL}/{spec['endpoint']}"
    content, attempts = request_with_retry(
        session,
        url,
        {
            "reg": "0",
            "tmfc1": tmfc,
            "tmfc2": tmfc,
            "disp": "1",
            "help": "1",
            "authKey": api_key,
        },
        timeout_seconds,
        max_attempts,
    )
    summary = validate_forecast_bytes(content, spec["source"], spec["issue_at"])
    return content, summary, attempts


def collect_region_reference(session, api_key, output_root, args):
    raw_path = Path(output_root) / "reference" / "mid_forecast_regions_raw.txt"
    metadata_path = (
        Path(output_root) / "reference" / "mid_forecast_regions.metadata.json"
    )
    if raw_path.exists() and metadata_path.exists() and not args.overwrite:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata.get("response_sha256") == sha256_bytes(raw_path.read_bytes()):
            print("SKIP: 해시가 일치하는 중기 예보구역 원문이 있습니다.")
            return 0
    if (raw_path.exists() or metadata_path.exists()) and not args.overwrite:
        raise RuntimeError(
            "중기 예보구역 원문과 메타데이터가 불일치합니다. 확인 후 "
            "--overwrite를 사용하세요."
        )
    content, attempts = request_with_retry(
        session,
        f"{API_BASE_URL}/{REGION_ENDPOINT}",
        {"tmfc": "0", "authKey": api_key},
        args.timeout_seconds,
        args.max_attempts,
    )
    summary = validate_region_bytes(content)
    write_bytes_atomic(raw_path, content)
    write_json(
        metadata_path,
        {
            "bronze_version": MID_FORECAST_BRONZE_VERSION,
            "source": "mid_forecast_regions",
            "source_encoding": SOURCE_ENCODING,
            **summary,
            "response_byte_size": len(content),
            "response_sha256": sha256_bytes(content),
            "api_request_attempt_count": attempts,
            "collected_at": now_seoul_iso(),
        },
    )
    return attempts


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


def collect_issue(session, api_key, issue_at, args):
    specs = build_request_specs(issue_at)
    saved = 0
    skipped = 0
    attempts = 0
    for spec in specs:
        raw_path, metadata_path = artifact_paths(args.output_root, spec)
        if not args.overwrite and completed_artifact(raw_path, metadata_path, spec):
            skipped += 1
            print("SKIP:", spec["source"], "해시 검증 완료")
            continue
        if (raw_path.exists() or metadata_path.exists()) and not args.overwrite:
            raise RuntimeError(
                f"기존 중기예보 Bronze와 메타데이터가 불일치합니다: {raw_path}"
            )
        content, summary, attempt_count = fetch_forecast(
            session,
            api_key,
            spec,
            args.timeout_seconds,
            args.max_attempts,
        )
        write_bytes_atomic(raw_path, content)
        write_json(
            metadata_path,
            {
                "bronze_version": MID_FORECAST_BRONZE_VERSION,
                "source": spec["source"],
                "api_endpoint": f"{API_BASE_URL}/{spec['endpoint']}",
                "tmfc": issue_at.strftime("%Y%m%d%H"),
                "forecast_issued_at": issue_at.isoformat(),
                "source_encoding": SOURCE_ENCODING,
                **summary,
                "response_byte_size": len(content),
                "response_sha256": sha256_bytes(content),
                "api_request_attempt_count": attempt_count,
                "collected_at": now_seoul_iso(),
                "timezone": "Asia/Seoul",
            },
        )
        saved += 1
        attempts += attempt_count
        print("SAVED:", spec["source"], summary, raw_path)
        if args.request_interval > 0:
            time.sleep(args.request_interval)

    issue_text = issue_at.strftime("%Y%m%d%H")
    write_json(
        Path(args.output_root) / f"issue={issue_text}" / "manifest.json",
        {
            "status": "PASS",
            "bronze_version": MID_FORECAST_BRONZE_VERSION,
            "tmfc": issue_text,
            "forecast_issued_at": issue_at.isoformat(),
            "expected_source_count": len(specs),
            "saved_source_count": saved,
            "skipped_source_count": skipped,
            "api_request_attempt_count": attempts,
            "completed_at": now_seoul_iso(),
        },
    )
    return saved, skipped, attempts


def main():
    configure_utf8_stdio()
    args = parse_args()
    start_date, end_date = parse_date_range(args.start_date, args.end_date)
    if args.request_interval < 0:
        raise ValueError("request-interval은 0 이상이어야 합니다.")
    if args.timeout_seconds <= 0 or args.max_attempts <= 0:
        raise ValueError("timeout-seconds와 max-attempts는 0보다 커야 합니다.")

    issues = list(iter_issue_times(start_date, end_date, args.issue_hour))
    planned_requests = len(issues) * len(SOURCES) + 1
    validate_execution_plan(planned_requests, args.confirm_large_run, args.dry_run)
    print("과거 중기기온·중기육상예보 전체 권역 Bronze 수집")
    print("issue date range:", args.start_date, "~", args.end_date)
    print("issue hour:", f"{args.issue_hour:02d}")
    print("issue count:", len(issues))
    print("planned request count:", planned_requests)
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
    attempts = collect_region_reference(session, api_key, args.output_root, args)
    saved = 0
    skipped = 0
    for index, issue_at in enumerate(issues, start=1):
        print()
        print(f"ISSUE [{index}/{len(issues)}]: {issue_at.isoformat()}")
        result = collect_issue(session, api_key, issue_at, args)
        saved += result[0]
        skipped += result[1]
        attempts += result[2]

    print()
    print("=" * 60)
    print("중기예보 Bronze 수집 결과")
    print("expected forecast sources:", len(issues) * len(SOURCES))
    print("saved forecast sources:", saved)
    print("skipped forecast sources:", skipped)
    print("API request attempts:", attempts)
    print("PASS: 발표시각별 D+4~D+7 중기예보 Bronze 수집을 완료했습니다.")


if __name__ == "__main__":
    main()
