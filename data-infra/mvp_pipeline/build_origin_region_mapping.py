"""
공영도매시장 표준 산지코드를 AI용 16개 지역으로 매핑한다.

이 코드는 기준표만 생성한다.
아직 경매 Silver와 결합하거나 출하량을 합산하지 않는다.
"""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from mvp_pipeline.common import (
    clean,
    configure_utf8_stdio,
    write_json,
)
from mvp_pipeline.contracts import REGIONS

DEFAULT_INPUT = Path("sample_data/standard_codes_full_raw.json")

DEFAULT_OUTPUT = Path("data/mvp/reference/origin_region_mapping.csv")

DEFAULT_REPORT = Path("data/mvp/quality/origin_region_mapping_build.json")

MAPPING_VERSION = "mvp_origin_region_v2"

# 경매 원천에서 확인된 비표준 산지코드 가운데 공식 우편번호 DB로
# 실제 지역을 교차검증한 코드만 제한적으로 보정한다.
# 일반적인 끝자리 제거 규칙은 구 우편번호와 충돌할 수 있어 사용하지 않는다.
VERIFIED_ORIGIN_CODE_OVERRIDES = {
    "623820": {
        "region_code": 5,
        "mapping_rule": "verified_current_postcode_right_padding:62382",
    },
}

# 우정사업본부의 현재 5자리 우편번호 앞 2자리 시도 범위다.
# 세종(30)은 AI 계약에 따라 충남(11)으로 합친다.
CURRENT_POSTCODE_PREFIX_RANGES = (
    (1, 9, 1),
    (10, 18, 8),
    (21, 23, 4),
    (24, 26, 9),
    (27, 29, 10),
    (30, 30, 11),
    (31, 33, 11),
    (34, 35, 6),
    (36, 40, 14),
    (41, 43, 3),
    (44, 45, 7),
    (46, 49, 2),
    (50, 53, 15),
    (54, 56, 12),
    (57, 59, 13),
    (61, 62, 5),
    (63, 63, 16),
)

FOREIGN_ORIGIN_TOKENS = {
    "기타국",
    "뉴질랜드",
    "미국",
    "베트남",
    "수입산",
    "외국",
    "외국산",
    "일본",
    "중국",
    "칠레",
    "캐나다",
    "페루",
    "호주",
}


# 산지명의 첫 단어를 고정 16개 지역코드로 연결한다.
# 이 규칙은 기준표를 만들 때만 사용한다.
# 실제 Spark 전처리는 생성된 산지코드 기준표를 사용한다.
REGION_TOKEN_TO_CODE = {
    # 서울
    "서울": 1,
    "서울특별시": 1,
    # 부산
    "부산": 2,
    "부산광역시": 2,
    # 대구
    "대구": 3,
    "대구광역시": 3,
    # 인천
    "인천": 4,
    "인천광역시": 4,
    # 광주
    "광주": 5,
    "광주광역시": 5,
    # 대전
    "대전": 6,
    "대전광역시": 6,
    # 울산
    "울산": 7,
    "울산광역시": 7,
    # 경기
    "경기": 8,
    "경기도": 8,
    # 강원
    "강원": 9,
    "강원도": 9,
    "강원특별자치도": 9,
    # 충북
    "충북": 10,
    "충청북도": 10,
    # 충남과 세종
    "충남": 11,
    "충청남도": 11,
    "세종시": 11,
    "세종특별자치시": 11,
    # 전북
    "전북": 12,
    "전라북도": 12,
    "전북특별자치도": 12,
    # 전남
    "전남": 13,
    "전라남도": 13,
    # 경북
    "경북": 14,
    "경상북도": 14,
    # 경남
    "경남": 15,
    "경상남도": 15,
    # 제주
    "제주": 16,
    "제주도": 16,
    "제주특별자치도": 16,
}


CSV_FIELDS = (
    "origin_code",
    "origin_name",
    "origin_first_token",
    "region_code",
    "region_name",
    "mapping_status",
    "mapping_rule",
    "mapping_version",
)


def parse_args():
    parser = argparse.ArgumentParser(
        description=("표준 산지코드를 AI용 16개 지역으로 매핑")
    )

    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT,
        help="표준코드 API 원본 JSON",
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="산지·지역 매핑 CSV",
    )

    parser.add_argument(
        "--report",
        type=Path,
        default=DEFAULT_REPORT,
        help="매핑 품질보고서 JSON",
    )

    parser.add_argument(
        "--observed-input",
        type=Path,
        default=None,
        help="경매 Silver에서 추출한 실제 산지코드 관측 CSV",
    )

    return parser.parse_args()


def normalize_space(value):
    """문자열 내부의 연속 공백을 하나로 통일한다."""
    return " ".join(clean(value).split())


def get_first_token(origin_name):
    """산지명의 첫 단어를 반환한다."""
    normalized_name = normalize_space(origin_name)

    if not normalized_name:
        return ""

    return normalized_name.split(
        " ",
        maxsplit=1,
    )[0]


def map_origin_name(
    origin_name,
    region_index,
):
    """
    산지명의 첫 단어를 이용해 지역을 찾는다.

    반환:
    - region_code
    - region_name
    - mapping_status
    - mapping_rule
    - first_token
    """
    normalized_name = normalize_space(origin_name)

    first_token = get_first_token(normalized_name)

    if not first_token:
        return {
            "region_code": "",
            "region_name": "",
            "mapping_status": "MISSING_ORIGIN_NAME",
            "mapping_rule": "missing_name",
            "first_token": "",
        }

    if first_token in FOREIGN_ORIGIN_TOKENS:
        return {
            "region_code": "",
            "region_name": "",
            "mapping_status": "EXCLUDED_FOREIGN",
            "mapping_rule": f"foreign_origin_token:{first_token}",
            "first_token": first_token,
        }

    region_code = REGION_TOKEN_TO_CODE.get(first_token)

    if region_code is None:
        return {
            "region_code": "",
            "region_name": "",
            "mapping_status": "UNMAPPED",
            "mapping_rule": (f"unmapped_first_token:{first_token}"),
            "first_token": first_token,
        }

    return {
        "region_code": region_code,
        "region_name": region_index[region_code],
        "mapping_status": "MAPPED",
        "mapping_rule": (f"first_token:{first_token}"),
        "first_token": first_token,
    }


def current_postcode_region_code(origin_code):
    """현재 5자리 우편번호를 16개 지역코드로 변환한다."""
    normalized_code = (
        origin_code[1:]
        if origin_code.isdigit()
        and len(origin_code) == 6
        and origin_code.startswith("0")
        else origin_code
    )
    if not normalized_code.isdigit() or len(normalized_code) != 5:
        return None

    prefix = int(normalized_code[:2])
    for start, end, region_code in CURRENT_POSTCODE_PREFIX_RANGES:
        if start <= prefix <= end:
            return region_code

    return None


def current_postcode_prefix(origin_code):
    """매핑 근거에 기록할 정규화된 현재 우편번호 앞 2자리를 반환한다."""
    normalized_code = (
        origin_code[1:]
        if origin_code.isdigit()
        and len(origin_code) == 6
        and origin_code.startswith("0")
        else origin_code
    )
    return normalized_code[:2]


def build_legacy_postcode_prefix_index(mapping_rows):
    """표준 산지코드에서 지역이 하나로 일치하는 과거 우편번호 앞 3자리를 만든다."""
    prefix_regions = {}

    for row in mapping_rows:
        origin_code = row["origin_code"]
        if (
            row["mapping_status"] != "MAPPED"
            or not origin_code.isdigit()
            or len(origin_code) != 6
        ):
            continue

        prefix_regions.setdefault(origin_code[:3], set()).add(int(row["region_code"]))

    return {
        prefix: next(iter(region_codes))
        for prefix, region_codes in prefix_regions.items()
        if len(region_codes) == 1
    }


def build_legacy_postcode_exact_index(mapping_rows):
    """이름으로 검증된 6자리 구 우편번호의 정확한 지역 인덱스를 만든다."""
    return {
        row["origin_code"]: int(row["region_code"])
        for row in mapping_rows
        if row["mapping_status"] == "MAPPED"
        and row["origin_code"].isdigit()
        and len(row["origin_code"]) == 6
    }


def truncated_legacy_postcode_region_code(origin_code, exact_index):
    """마지막 0이 빠진 구 우편번호를 정확한 기준코드가 있을 때만 복구한다."""
    if (
        not origin_code.isdigit()
        or len(origin_code) != 5
        or current_postcode_region_code(origin_code) is not None
    ):
        return None, None

    candidate = f"{origin_code}0"
    region_code = exact_index.get(candidate)
    return region_code, candidate if region_code is not None else None


def map_observed_origin(
    origin_code,
    origin_name,
    region_index,
    legacy_postcode_prefix_index,
    legacy_postcode_exact_index=None,
):
    """실제 경매에 나온 산지명과 우편번호형 코드를 안전한 규칙 순서로 매핑한다."""
    name_mapping = map_origin_name(
        origin_name=origin_name,
        region_index=region_index,
    )

    if origin_code.startswith("800"):
        name_mapping.update(
            {
                "region_code": "",
                "region_name": "",
                "mapping_status": "EXCLUDED_FOREIGN",
                "mapping_rule": f"foreign_origin_code:{origin_code}",
            }
        )
        return name_mapping

    if name_mapping["mapping_status"] in {"MAPPED", "EXCLUDED_FOREIGN"}:
        return name_mapping

    verified_override = VERIFIED_ORIGIN_CODE_OVERRIDES.get(origin_code)
    if (
        name_mapping["mapping_status"] == "MISSING_ORIGIN_NAME"
        and verified_override is not None
    ):
        region_code = verified_override["region_code"]
        name_mapping.update(
            {
                "region_code": region_code,
                "region_name": region_index[region_code],
                "mapping_status": "MAPPED",
                "mapping_rule": verified_override["mapping_rule"],
            }
        )
        return name_mapping

    region_code = current_postcode_region_code(origin_code)
    if region_code is not None:
        name_mapping.update(
            {
                "region_code": region_code,
                "region_name": region_index[region_code],
                "mapping_status": "MAPPED",
                "mapping_rule": (
                    f"current_postcode_prefix:{current_postcode_prefix(origin_code)}"
                ),
            }
        )
        return name_mapping

    region_code, candidate = truncated_legacy_postcode_region_code(
        origin_code,
        legacy_postcode_exact_index or {},
    )
    if (
        name_mapping["mapping_status"] == "MISSING_ORIGIN_NAME"
        and region_code is not None
    ):
        name_mapping.update(
            {
                "region_code": region_code,
                "region_name": region_index[region_code],
                "mapping_status": "MAPPED",
                "mapping_rule": (f"legacy_postcode_trailing_zero_repair:{candidate}"),
            }
        )
        return name_mapping

    if origin_code.isdigit() and len(origin_code) == 6:
        region_code = legacy_postcode_prefix_index.get(origin_code[:3])
        if region_code is not None:
            name_mapping.update(
                {
                    "region_code": region_code,
                    "region_name": region_index[region_code],
                    "mapping_status": "MAPPED",
                    "mapping_rule": f"legacy_postcode_prefix:{origin_code[:3]}",
                }
            )

    return name_mapping


def load_origin_rows(path):
    """표준코드 JSON에서 산지코드 목록을 읽는다."""
    if not path.exists():
        raise RuntimeError(f"표준코드 원본이 없습니다: {path.resolve()}")

    payload = json.loads(path.read_text(encoding="utf-8"))

    origin_rows = payload.get(
        "placeOrigins",
        [],
    )

    if not origin_rows:
        raise RuntimeError("표준코드 원본에 placeOrigins가 없습니다.")

    return origin_rows


def build_mapping_rows(origin_rows, observed_rows=None):
    """전체 표준 산지코드의 지역 매핑 행을 만든다."""
    region_index = {row["region_code"]: row["region_name"] for row in REGIONS}

    mapping_rows = []
    seen_codes = set()
    duplicate_codes = []

    for source_row in origin_rows:
        origin_code = clean(source_row.get("plor_cd"))

        origin_name = normalize_space(source_row.get("plor_nm"))

        if not origin_code:
            continue

        if origin_code in seen_codes:
            duplicate_codes.append(origin_code)
            continue

        seen_codes.add(origin_code)

        mapping = map_origin_name(
            origin_name=origin_name,
            region_index=region_index,
        )

        if origin_code.startswith("800"):
            mapping.update(
                {
                    "region_code": "",
                    "region_name": "",
                    "mapping_status": "EXCLUDED_FOREIGN",
                    "mapping_rule": f"foreign_origin_code:{origin_code}",
                }
            )

        mapping_rows.append(
            {
                "origin_code": origin_code,
                "origin_name": origin_name,
                "origin_first_token": (mapping["first_token"]),
                "region_code": (mapping["region_code"]),
                "region_name": (mapping["region_name"]),
                "mapping_status": (mapping["mapping_status"]),
                "mapping_rule": (mapping["mapping_rule"]),
                "mapping_version": (MAPPING_VERSION),
            }
        )

    if duplicate_codes:
        raise RuntimeError(
            f"중복된 산지코드가 있습니다: {sorted(set(duplicate_codes))[:20]}"
        )

    legacy_postcode_exact_index = build_legacy_postcode_exact_index(mapping_rows)

    for row in mapping_rows:
        if row["mapping_status"] != "MISSING_ORIGIN_NAME":
            continue
        verified_override = VERIFIED_ORIGIN_CODE_OVERRIDES.get(row["origin_code"])
        if verified_override is not None:
            region_code = verified_override["region_code"]
            row.update(
                {
                    "region_code": region_code,
                    "region_name": region_index[region_code],
                    "mapping_status": "MAPPED",
                    "mapping_rule": verified_override["mapping_rule"],
                }
            )
            continue
        region_code, candidate = truncated_legacy_postcode_region_code(
            row["origin_code"],
            legacy_postcode_exact_index,
        )
        if region_code is None:
            continue
        row.update(
            {
                "region_code": region_code,
                "region_name": region_index[region_code],
                "mapping_status": "MAPPED",
                "mapping_rule": (f"legacy_postcode_trailing_zero_repair:{candidate}"),
            }
        )

    legacy_postcode_prefix_index = build_legacy_postcode_prefix_index(mapping_rows)
    legacy_postcode_exact_index = build_legacy_postcode_exact_index(mapping_rows)

    observed_by_code = {}
    for observed_row in observed_rows or []:
        origin_code = clean(observed_row.get("origin_code"))
        if not origin_code or origin_code in seen_codes:
            continue

        try:
            row_count = int(observed_row.get("row_count") or 0)
        except (TypeError, ValueError):
            row_count = 0

        existing = observed_by_code.get(origin_code)
        if existing is None or row_count > existing["row_count"]:
            observed_by_code[origin_code] = {
                "origin_name": normalize_space(observed_row.get("origin_name")),
                "row_count": row_count,
            }

    for origin_code, observed in observed_by_code.items():
        origin_name = observed["origin_name"]
        mapping = map_observed_origin(
            origin_code=origin_code,
            origin_name=origin_name,
            region_index=region_index,
            legacy_postcode_prefix_index=legacy_postcode_prefix_index,
            legacy_postcode_exact_index=legacy_postcode_exact_index,
        )
        mapping_rows.append(
            {
                "origin_code": origin_code,
                "origin_name": origin_name,
                "origin_first_token": mapping["first_token"],
                "region_code": mapping["region_code"],
                "region_name": mapping["region_name"],
                "mapping_status": mapping["mapping_status"],
                "mapping_rule": mapping["mapping_rule"],
                "mapping_version": MAPPING_VERSION,
            }
        )

    mapping_rows.sort(key=lambda row: row["origin_code"])

    return mapping_rows


def write_mapping_csv(path, rows):
    """산지·지역 매핑표를 UTF-8 CSV로 저장한다."""
    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = path.with_suffix(f"{path.suffix}.tmp")

    with temporary_path.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=CSV_FIELDS,
        )

        writer.writeheader()
        writer.writerows(rows)

    temporary_path.replace(path)


def load_observed_rows(path):
    """Spark가 만든 실제 경매 산지코드 관측 CSV를 읽는다."""
    if path is None:
        return []
    if not path.exists():
        raise RuntimeError(f"실제 산지코드 관측 파일이 없습니다: {path.resolve()}")

    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def build_report(rows):
    """매핑 결과의 개수와 비율을 계산한다."""
    status_counts = Counter(row["mapping_status"] for row in rows)

    region_counts = Counter(
        row["region_name"] for row in rows if row["mapping_status"] == "MAPPED"
    )

    unmapped_token_counts = Counter(
        row["origin_first_token"] for row in rows if row["mapping_status"] == "UNMAPPED"
    )

    total_count = len(rows)
    mapped_count = status_counts.get("MAPPED", 0)
    excluded_foreign_count = status_counts.get("EXCLUDED_FOREIGN", 0)
    domestic_candidate_count = total_count - excluded_foreign_count

    return {
        "mapping_version": MAPPING_VERSION,
        "total_origin_code_count": total_count,
        "mapped_origin_code_count": mapped_count,
        "excluded_foreign_origin_code_count": excluded_foreign_count,
        "unmapped_origin_code_count": (domestic_candidate_count - mapped_count),
        "code_mapping_coverage": (
            mapped_count / domestic_candidate_count
            if domestic_candidate_count
            else None
        ),
        "status_counts": dict(sorted(status_counts.items())),
        "region_code_counts": dict(sorted(region_counts.items())),
        "top_unmapped_first_tokens": [
            {
                "first_token": token,
                "count": count,
            }
            for token, count in unmapped_token_counts.most_common(50)
        ],
    }


def main():
    configure_utf8_stdio()
    args = parse_args()

    origin_rows = load_origin_rows(args.input)

    observed_rows = load_observed_rows(args.observed_input)

    mapping_rows = build_mapping_rows(
        origin_rows,
        observed_rows=observed_rows,
    )

    write_mapping_csv(
        path=args.output,
        rows=mapping_rows,
    )

    report = build_report(mapping_rows)

    write_json(
        args.report,
        report,
    )

    print("산지·지역 기준표 생성 결과")
    print(
        "total origin codes:",
        report["total_origin_code_count"],
    )
    print(
        "mapped origin codes:",
        report["mapped_origin_code_count"],
    )
    print(
        "unmapped origin codes:",
        report["unmapped_origin_code_count"],
    )
    print(
        "code mapping coverage:",
        f"{report['code_mapping_coverage']:.3%}",
    )
    print(
        "status counts:",
        report["status_counts"],
    )
    print(
        "mapping output:",
        args.output.resolve(),
    )
    print(
        "quality report:",
        args.report.resolve(),
    )

    print("PASS: 표준 산지코드의 16개 지역 기준표를 생성했습니다.")


if __name__ == "__main__":
    main()
