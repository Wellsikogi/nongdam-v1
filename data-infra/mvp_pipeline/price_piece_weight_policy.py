"""운영 가격의 개·포기 중량 기준표 검증."""

import csv
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ITEM_CODES = frozenset(
    {
        "APPLE",
        "PEAR",
        "WATERMELON",
        "CABBAGE",
        "CABBAGE_ROUND",
        "CUCUMBER",
        "AEHOBAK",
        "ZUCCHINI",
        "RADISH",
        "PAPRIKA",
        "MELON",
        "BROCCOLI",
    }
)
APPLIED_STATUSES = frozenset({"PROPOSED", "PROJECT_ESTIMATE"})
ALLOWED_STATUSES = APPLIED_STATUSES | {"NEEDS_REVIEW"}
REQUIRED_COLUMNS = (
    "item_code",
    "source_item_code",
    "source_variety_code",
    "original_unit",
    "valid_from_mmdd",
    "valid_to_mmdd",
    "grams_per_unit",
    "grade_scope",
    "basis",
    "source",
    "verified_on",
    "status",
    "note",
)


def read_policy(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not set(REQUIRED_COLUMNS).issubset(reader.fieldnames or []):
            raise ValueError("개당 중량 기준표의 필수 열이 없습니다.")
        rows = list(reader)
    validate_policy_rows(rows)
    return rows


def validate_policy_rows(rows):
    if not rows:
        raise ValueError("개당 중량 기준표가 비어 있습니다.")
    spans = defaultdict(list)
    accepted = 0
    for row in rows:
        status = row.get("status", "")
        if status not in ALLOWED_STATUSES:
            raise ValueError(f"알 수 없는 개당 중량 상태: {status}")
        if row.get("item_code") not in ITEM_CODES:
            raise ValueError(f"대상 12품목 외 중량 기준: {row.get('item_code')}")
        if row.get("original_unit") not in {"개", "포기", "통", "kg(그물망 3포기)"}:
            raise ValueError(f"잘못된 원본 단위: {row.get('original_unit')}")
        if row.get("grade_scope") != "상품":
            raise ValueError("개당 중량 기준은 상품 등급에만 적용합니다.")
        try:
            start = (
                datetime.strptime("2000" + row["valid_from_mmdd"], "%Y%m%d")
                .timetuple()
                .tm_yday
            )
            end = (
                datetime.strptime("2000" + row["valid_to_mmdd"], "%Y%m%d")
                .timetuple()
                .tm_yday
            )
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"잘못된 중량 기준 기간: {row}") from error
        if start > end:
            raise ValueError(f"중량 기준 기간이 역순입니다: {row}")
        key = tuple(
            row[field]
            for field in (
                "item_code",
                "source_item_code",
                "source_variety_code",
                "original_unit",
                "grade_scope",
            )
        )
        if any(
            start <= old_end and old_start <= end for old_start, old_end in spans[key]
        ):
            raise ValueError(f"중량 기준 기간 중복: {key}")
        spans[key].append((start, end))
        if status in APPLIED_STATUSES:
            try:
                grams = float(row["grams_per_unit"])
            except (KeyError, TypeError, ValueError) as error:
                raise ValueError(f"적용 중량이 없습니다: {key}") from error
            if not 0 < grams < 100_000:
                raise ValueError(f"적용 중량 범위가 잘못되었습니다: {key}")
            if not row.get("basis") or not row.get("source"):
                raise ValueError(f"적용 중량의 근거가 없습니다: {key}")
            accepted += 1
    if not accepted:
        raise ValueError("적용 가능한 개당 중량 기준이 없습니다.")
    return {"row_count": len(rows), "applied_row_count": accepted}
