"""MVP 파이프라인에서 공통으로 사용하는 작은 입출력 유틸리티."""

import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# 한국 표준시는 일광절약시간제를 사용하지 않으므로 고정 UTC+9로 안전하게 표현한다.
# 이 방식은 Windows 로컬 Python에 tzdata 패키지가 없어도 동작한다.
SEOUL_TZ = timezone(timedelta(hours=9), name="Asia/Seoul")


def configure_utf8_stdio():
    """Windows와 Docker 양쪽에서 한글 로그가 깨지지 않게 한다."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name)
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="strict")


def clean(value):
    if value is None:
        return ""
    return str(value).strip()


def parse_number(value):
    text = clean(value).replace(",", "")
    if text in {"", "-", "null", "None"}:
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def normalize_items(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        return [value]
    raise TypeError(f"예상하지 못한 API item 형식: {type(value).__name__}")


def parse_openapi_payload(payload):
    root = payload.get("response", payload)
    header = root.get("header") or {}
    body = root.get("body") or {}
    result_code = clean(header.get("resultCode"))
    result_message = clean(header.get("resultMsg"))
    if result_code not in {"0", "00", "INFO-0"}:
        raise RuntimeError(
            f"공공데이터 API 오류: {result_code or 'UNKNOWN'} / "
            f"{result_message or '메시지 없음'}"
        )
    items_container = body.get("items") or {}
    items = normalize_items(items_container.get("item"))
    return body, items


def now_seoul_iso():
    return datetime.now(SEOUL_TZ).isoformat(timespec="seconds")


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(path)
