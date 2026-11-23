#!/usr/bin/env python3
"""Docker와 프로젝트 패키지 없이 실행하는 팀 분산 단기예보 수집기."""

import argparse
import getpass
import hashlib
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    import requests
except ModuleNotFoundError:
    print("requests 라이브러리가 없습니다.")
    print('먼저 실행하세요: python -m pip install "requests>=2.31,<3"')
    raise SystemExit(1) from None


API_URL = "https://apihub.kma.go.kr/api/typ01/cgi-bin/url/nph-dfs_shrt_grd"
BRONZE_VERSION = "mvp_short_forecast_grid_bronze_v1"
GRID_WIDTH = 149
GRID_HEIGHT = 253
EXPECTED_VALUE_COUNT = GRID_WIDTH * GRID_HEIGHT
REQUESTS_PER_ISSUE = 150
ISSUE_HOUR = 8
REQUEST_INTERVAL_SECONDS = 0.30
TIMEOUT_SECONDS = 120
MAX_ATTEMPTS = 3
SEOUL_TZ = timezone(timedelta(hours=9), name="Asia/Seoul")
VARIABLE_ORDER = {"TMP": 0, "PCP": 1, "TMN": 2, "TMX": 3}
MISSING_VALUES = {
    "TMP": {-50.0, -99.0},
    "TMN": {-50.0, -99.0},
    "TMX": {-50.0, -99.0},
    "PCP": {-99.0},
}

# 데이터 담당자가 확정한 비중복 발표일 범위다. 팀원은 날짜를 수정하지 않는다.
ASSIGNMENTS = {
    "A": (("20230908", "20240502"),),
    "B": (("20240503", "20240731"), ("20240907", "20250201")),
    "C": (("20250202", "20250731"), ("20250829", "20251024")),
    "D": (("20251025", "20260127"),),
    # E는 데이터 담당자 PC에 부분 저장된 세 발표일을 먼저 마무리한다.
    "E": (
        ("20230907", "20230907"),
        ("20240906", "20240906"),
        ("20250828", "20250828"),
        ("20260128", "20260502"),
    ),
    "F": (("20260503", "20260731"),),
}


class DailyQuotaExceeded(RuntimeError):
    """기상청 일일 호출 용량이 끝났을 때 재실행 안내를 위한 예외."""


def configure_utf8_stdio():
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name)
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def default_output_root():
    script_dir = Path(__file__).resolve().parent
    return script_dir / "short_forecast_output"


def parse_args():
    parser = argparse.ArgumentParser(
        description="팀 분산용 과거 단기예보 전국 격자 수집기"
    )
    parser.add_argument("worker", choices=tuple(ASSIGNMENTS), help="담당 문자 A~F")
    parser.add_argument(
        "--status-only",
        action="store_true",
        help="API를 호출하지 않고 현재 완료 발표일만 확인",
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=None,
        help="데이터 저장 폴더. 일반 팀원은 지정하지 않음",
    )
    return parser.parse_args()


def now_seoul_iso():
    return datetime.now(SEOUL_TZ).isoformat(timespec="seconds")


def write_json_atomic(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    temporary_path.replace(path)


def write_bytes_atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_bytes(content)
    temporary_path.replace(path)


def parse_date(value):
    return datetime.strptime(value, "%Y%m%d").date()


def iter_issue_times(ranges):
    for start_text, end_text in ranges:
        current = parse_date(start_text)
        end = parse_date(end_text)
        while current <= end:
            yield datetime(
                current.year,
                current.month,
                current.day,
                ISSUE_HOUR,
                tzinfo=SEOUL_TZ,
            )
            current += timedelta(days=1)


def build_request_specs(issue_at):
    specs = []
    for horizon in (1, 2, 3):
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
            specs.append(
                {
                    "issue_at": issue_at,
                    "valid_at": datetime(
                        valid_date.year,
                        valid_date.month,
                        valid_date.day,
                        hour,
                        tzinfo=SEOUL_TZ,
                    ),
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


def parse_grid_bytes(content, variable):
    text = decode_response(content)
    tokens = [token for token in re.split(r"[\s,]+", text.strip()) if token]
    try:
        values = [float(token) for token in tokens]
    except ValueError as error:
        raise RuntimeError(
            f"{variable} 응답이 숫자 격자가 아닙니다: {text[:300]!r}"
        ) from error
    if len(values) != EXPECTED_VALUE_COUNT:
        raise RuntimeError(
            "전국 격자 개수가 맞지 않습니다: "
            f"expected={EXPECTED_VALUE_COUNT}, actual={len(values)}"
        )
    if any(not math.isfinite(value) for value in values):
        raise RuntimeError(f"{variable} 격자에 유한수가 아닌 값이 있습니다.")

    missing_values = MISSING_VALUES[variable]
    valid_values = [value for value in values if value not in missing_values]
    if variable == "PCP" and any(value < 0 for value in valid_values):
        raise RuntimeError("PCP 격자에 결측 표식 외의 음수가 있습니다.")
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
    directory = output_root / f"issue={issue_text}" / f"valid_date={valid_date_text}"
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
            metadata.get("bronze_version") == BRONZE_VERSION,
            metadata.get("tmfc") == spec["issue_at"].strftime("%Y%m%d%H"),
            metadata.get("tmef") == spec["valid_at"].strftime("%Y%m%d%H"),
            metadata.get("variable") == spec["variable"],
            metadata.get("received_value_count") == EXPECTED_VALUE_COUNT,
            metadata.get("response_sha256") == sha256_bytes(content),
        )
    )


def remove_artifact_pair(raw_path, metadata_path):
    raw_path.unlink(missing_ok=True)
    metadata_path.unlink(missing_ok=True)


def issue_manifest_path(output_root, issue_at):
    return output_root / f"issue={issue_at.strftime('%Y%m%d%H')}" / "manifest.json"


def completed_issue(output_root, issue_at):
    manifest_path = issue_manifest_path(output_root, issue_at)
    if not manifest_path.exists():
        return False
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return all(
        (
            manifest.get("status") == "PASS",
            manifest.get("bronze_version") == BRONZE_VERSION,
            manifest.get("tmfc") == issue_at.strftime("%Y%m%d%H"),
            manifest.get("expected_request_count") == REQUESTS_PER_ISSUE,
        )
    )


def fetch_grid(session, api_key, spec):
    tmfc = spec["issue_at"].strftime("%Y%m%d%H")
    tmef = spec["valid_at"].strftime("%Y%m%d%H")
    params = {
        "tmfc": tmfc,
        "tmef": tmef,
        "vars": spec["variable"],
        "authKey": api_key,
    }
    last_error = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = session.get(
                API_URL,
                params=params,
                timeout=(10, TIMEOUT_SECONDS),
            )
            preview = decode_response(response.content)[:300]
            if response.status_code == 403 and "일일 최대 호출 용량" in preview:
                raise DailyQuotaExceeded(preview)
            if response.status_code != 200:
                raise RuntimeError(f"HTTP {response.status_code}: {preview!r}")
            summary = parse_grid_bytes(response.content, spec["variable"])
            return response.content, summary, attempt
        except DailyQuotaExceeded:
            raise
        except (requests.RequestException, RuntimeError, UnicodeDecodeError) as error:
            last_error = error
            if attempt < MAX_ATTEMPTS:
                time.sleep(attempt * 2)
    raise RuntimeError(
        "단기예보 요청이 반복 실패했습니다: "
        f"tmfc={tmfc}, tmef={tmef}, variable={spec['variable']}, "
        f"error={last_error}"
    )


def build_metadata(spec, content, summary, attempt_count):
    return {
        "bronze_version": BRONZE_VERSION,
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


def collect_issue(session, api_key, output_root, issue_at):
    if completed_issue(output_root, issue_at):
        return {"saved": 0, "skipped": REQUESTS_PER_ISSUE, "api_requests": 0}

    specs = build_request_specs(issue_at)
    saved = 0
    skipped = 0
    api_requests = 0
    issue_text = issue_at.strftime("%Y%m%d%H")

    for index, spec in enumerate(specs, start=1):
        raw_path, metadata_path = artifact_paths(output_root, spec)
        if completed_artifact(raw_path, metadata_path, spec):
            skipped += 1
            continue
        if raw_path.exists() or metadata_path.exists():
            remove_artifact_pair(raw_path, metadata_path)
            print(f"  REPAIR {index}/150: 불완전한 요청 파일만 다시 받습니다.")

        content, summary, attempts = fetch_grid(session, api_key, spec)
        write_bytes_atomic(raw_path, content)
        write_json_atomic(
            metadata_path,
            build_metadata(spec, content, summary, attempts),
        )
        saved += 1
        api_requests += attempts
        if saved == 1 or saved % 10 == 0 or index == len(specs):
            print(f"  SAVED issue={issue_text} request={index}/150 new={saved}")
        if REQUEST_INTERVAL_SECONDS > 0 and index < len(specs):
            time.sleep(REQUEST_INTERVAL_SECONDS)

    write_json_atomic(
        issue_manifest_path(output_root, issue_at),
        {
            "status": "PASS",
            "bronze_version": BRONZE_VERSION,
            "tmfc": issue_text,
            "forecast_issued_at": issue_at.isoformat(),
            "expected_request_count": len(specs),
            "saved_request_count": saved,
            "skipped_request_count": skipped,
            "api_request_attempt_count": api_requests,
            "horizons": [1, 2, 3],
            "variables": ["PCP", "TMN", "TMP", "TMX"],
            "completed_at": now_seoul_iso(),
        },
    )
    return {"saved": saved, "skipped": skipped, "api_requests": api_requests}


def write_status_report(worker, output_root, issues):
    completed = [
        issue.strftime("%Y%m%d%H")
        for issue in issues
        if completed_issue(output_root, issue)
    ]
    report = {
        "worker": worker,
        "generated_at": now_seoul_iso(),
        "bronze_version": BRONZE_VERSION,
        "expected_issue_count": len(issues),
        "completed_issue_count": len(completed),
        "remaining_issue_count": len(issues) - len(completed),
        "completion_ratio": len(completed) / len(issues) if issues else 1.0,
        "expected_request_count": len(issues) * REQUESTS_PER_ISSUE,
        "output_root": str(output_root.resolve()),
        "first_completed_issue": completed[0] if completed else None,
        "last_completed_issue": completed[-1] if completed else None,
    }
    report_path = output_root / f"worker_{worker}_status.json"
    write_json_atomic(report_path, report)
    print(
        "진행률:",
        f"{report['completed_issue_count']}/{report['expected_issue_count']}",
        f"({report['completion_ratio']:.1%})",
    )
    print("상태 파일:", report_path.resolve())
    return report


def main():
    configure_utf8_stdio()
    args = parse_args()
    worker = args.worker.upper()
    ranges = ASSIGNMENTS[worker]
    output_root = args.output_root or default_output_root()
    issues = list(iter_issue_times(ranges))

    print("=" * 60)
    print("기상청 과거 단기예보 독립 실행 수집기")
    print("담당 코드:", worker)
    print("담당 발표일:")
    for start_date, end_date in ranges:
        print(f"  - {start_date} ~ {end_date}")
    print("예상 발표일:", len(issues))
    print("예상 요청 수:", len(issues) * REQUESTS_PER_ISSUE)
    print("저장 위치:", output_root.resolve())
    print("=" * 60)

    if args.status_only:
        write_status_report(worker, output_root, issues)
        return 0

    api_key = os.environ.get("KMA_API_KEY", "").strip()
    if api_key:
        print("KMA_API_KEY 환경변수에서 인증키를 읽었습니다.")
    else:
        api_key = getpass.getpass(
            "본인의 기상청 API허브 인증키를 붙여넣고 Enter를 누르세요: "
        ).strip()
    if not api_key:
        print("오류: 인증키가 비어 있습니다.")
        return 1

    session = requests.Session()
    session.headers.update({"User-Agent": "nongdam-forecast-collector/standalone-1"})

    try:
        for issue_index, issue_at in enumerate(issues, start=1):
            if completed_issue(output_root, issue_at):
                continue
            print(
                f"[{issue_index}/{len(issues)}] 발표일 "
                f"{issue_at.strftime('%Y-%m-%d %H:%M')}"
            )
            collect_issue(session, api_key, output_root, issue_at)
    except DailyQuotaExceeded:
        print()
        print("오늘의 API 호출 용량 5GB를 모두 사용했습니다. 정상적인 중단입니다.")
        print("다음 호출 가능일에 같은 명령을 실행하면 자동으로 이어받습니다.")
        write_status_report(worker, output_root, issues)
        return 0
    except KeyboardInterrupt:
        print()
        print("사용자가 실행을 중단했습니다. 저장 완료 파일은 유지됩니다.")
        print("다음에 같은 명령을 실행하면 자동으로 이어받습니다.")
        write_status_report(worker, output_root, issues)
        return 130
    except Exception as error:  # noqa: BLE001 - 팀원에게 오류를 그대로 전달한다.
        print()
        print("호출 한도 이외의 오류가 발생했습니다:", error)
        print("이 메시지를 데이터 담당자에게 전달하세요.")
        write_status_report(worker, output_root, issues)
        return 1
    finally:
        session.close()

    report = write_status_report(worker, output_root, issues)
    if report["remaining_issue_count"] == 0:
        print("PASS: 담당 범위 수집이 모두 완료됐습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
