"""대용량 변환을 시작하기 전에 MVP 데이터 계약 기준파일을 빠르게 검증한다."""

import argparse
import csv
import json
from pathlib import Path

from mvp_pipeline.common import configure_utf8_stdio, write_json
from mvp_pipeline.contracts import (
    ASOS_STATION_SELECTION_VERSION,
    CONTRACT_VERSION,
    FORECAST_GRID_MAPPING_VERSION,
    MID_FORECAST_SILVER_VERSION,
    PRICE_VARIETY_MAPPING_VERSION,
    SHIPMENT_GOLD_VERSION,
    SHORT_FORECAST_SILVER_VERSION,
    WEATHER_FORECAST_GOLD_VERSION,
    WHOLESALE_MARKET_MAPPING_VERSION,
)
from mvp_pipeline.price_reference import load_price_references
from mvp_pipeline.reference_data import item_name_index, load_item_source_mapping

EXPECTED_ITEMS = item_name_index(load_item_source_mapping())
EXPECTED_REGIONS = {
    str(code): name
    for code, name in (
        (1, "서울"),
        (2, "부산"),
        (3, "대구"),
        (4, "인천"),
        (5, "광주"),
        (6, "대전"),
        (7, "울산"),
        (8, "경기"),
        (9, "강원"),
        (10, "충북"),
        (11, "충남"),
        (12, "전북"),
        (13, "전남"),
        (14, "경북"),
        (15, "경남"),
        (16, "제주"),
    )
}
EXPECTED_PRICE_CITIES = {
    "1101": "서울",
    "2100": "부산",
    "2200": "대구",
    "2401": "광주",
    "2501": "대전",
}
EXPECTED_ELIGIBILITY_VERSION = "mvp_auction_variety_v3"
OPERATIONAL_ELIGIBILITY_VERSION = "operational_auction_variety_v1"
EXPECTED_ORIGIN_MAPPING_VERSION = "mvp_origin_region_v2"
EXPECTED_STATION_MAPPING_VERSION = "mvp_asos_station_region_v1"
REQUIRED_PROCESSED_EXCLUSIONS = {
    ("CABBAGE", "09"): "우거지",
    ("CABBAGE", "11"): "절임배추",
    ("ONION", "04"): "깐양파",
    ("ONION", "10"): "건양파",
}
CRITICAL_ORIGIN_REGIONS = {
    "339000": "11",  # 세종시 → 충남
    "500000": "5",  # 광주광역시 → 광주
    "501000": "5",
    "502000": "5",
    "503000": "5",
    "506000": "5",
    "515000": "13",  # 전라남도 → 전남
    "520000": "13",
    "534000": "13",
    "908000": "11",  # 세종시 → 충남
}
CRITICAL_STATION_REGIONS = {
    "156": "5",  # 광주
    "165": "13",  # 목포
    "239": "11",  # 세종 → 충남
    "259": "13",  # 강진군
}

DEFAULT_ITEM_MASTER = Path("data/mvp/gold/item_master.csv")
DEFAULT_REGION_MASTER = Path("data/mvp/gold/region_master.csv")
DEFAULT_PRICE_CITY_MASTER = Path("data/mvp/reference/price_city_master.csv")
DEFAULT_PRICE_VARIETY_MAPPING = Path("data/mvp/reference/price_variety_mapping.csv")
DEFAULT_PRICE_VARIETY_EXCLUSION = Path("data/mvp/reference/price_variety_exclusion.csv")
DEFAULT_WHOLESALE_MARKET_MAPPING = Path(
    "data/mvp/reference/wholesale_market_mapping.csv"
)
DEFAULT_VARIETY_ELIGIBILITY = Path("data/mvp/reference/auction_variety_eligibility.csv")
DEFAULT_ORIGIN_MAPPING = Path("data/mvp/reference/origin_region_mapping.csv")
DEFAULT_STATION_MAPPING = Path("data/mvp/reference/asos_station_region_mapping.csv")
DEFAULT_STATION_SELECTION = Path("data/mvp/reference/asos_station_selection.csv")
DEFAULT_STATION_SELECTION_REPORT = Path(
    "data/mvp/quality/asos_station_selection_validation.json"
)
DEFAULT_FORECAST_GRID_MAPPING = Path("data/mvp/reference/forecast_grid_mapping.csv")
DEFAULT_FORECAST_GRID_REPORT = Path("data/mvp/quality/forecast_grid_mapping_build.json")
DEFAULT_SHORT_FORECAST_SILVER_REPORT = Path(
    "data/mvp/quality/short_forecast_daily_grid_silver.json"
)
DEFAULT_MID_FORECAST_SILVER_REPORT = Path(
    "data/mvp/quality/mid_forecast_regional_silver.json"
)
DEFAULT_WEATHER_FORECAST_GOLD_REPORT = Path(
    "data/mvp/quality/regional_weather_forecast_gold.json"
)
DEFAULT_WEATHER_FORECAST_HANDOFF_REPORT = Path(
    "data/mvp/quality/regional_weather_forecast_handoff.json"
)
DEFAULT_REPORT = Path("data/mvp/quality/contract_preflight_validation.json")
DEFAULT_PRICE_HISTORY_REPORT = Path(
    "data/mvp/quality/price_history_contract_validation.json"
)
DEFAULT_SHIPMENT_GOLD_SMOKE_REPORT = Path(
    "data/mvp/quality/regional_shipment_monthly_2023_08_v2_smoke_validation.json"
)


def parse_args():
    parser = argparse.ArgumentParser(description="MVP 계약 기준파일 사전검사")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    return parser.parse_args()


def read_csv(path):
    if not path.exists():
        raise RuntimeError(f"계약 기준파일이 없습니다: {path.resolve()}")
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def add_error(errors, dataset, message, **details):
    errors.append({"dataset": dataset, "message": message, **details})


def assert_exact_master(rows, key_field, name_field, expected, dataset, errors):
    actual = {row[key_field]: row[name_field] for row in rows}
    duplicate_count = len(rows) - len(actual)
    if duplicate_count:
        add_error(
            errors,
            dataset,
            "중복 코드가 있습니다.",
            duplicate_count=duplicate_count,
        )
    if actual != expected:
        add_error(
            errors,
            dataset,
            "계약에 고정된 코드·이름 목록과 다릅니다.",
            expected=expected,
            actual=actual,
        )


def validate_shipment_gold_smoke_report(
    path=DEFAULT_SHIPMENT_GOLD_SMOKE_REPORT,
):
    """출하량 Gold Smoke가 현재 계약과 품질 게이트를 통과했는지 확인한다."""
    errors = []
    warnings = []
    summary = {
        "shipment_gold_smoke_report_exists": path.exists(),
        "shipment_gold_smoke_status": None,
        "shipment_gold_smoke_incomplete_item_month_count": None,
    }
    if not path.exists():
        warnings.append(
            {
                "dataset": "regional_shipment_monthly",
                "message": (
                    "현재 출하량 Gold 버전의 대표 1개월 Smoke 품질보고서가 없습니다. "
                    "대용량 Gold 실행 전에 생성해야 합니다."
                ),
                "expected_version": SHIPMENT_GOLD_VERSION,
            }
        )
        return {"errors": errors, "warnings": warnings, "summary": summary}

    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        add_error(
            errors,
            "regional_shipment_monthly",
            "출하량 Gold Smoke 품질보고서를 읽을 수 없습니다.",
            report=str(path),
            reason=str(error),
        )
        return {"errors": errors, "warnings": warnings, "summary": summary}

    summary["shipment_gold_smoke_status"] = report.get("status")
    summary["shipment_gold_smoke_incomplete_item_month_count"] = report.get(
        "incomplete_item_month_count"
    )
    if report.get("data_contract_version") != CONTRACT_VERSION:
        add_error(
            errors,
            "regional_shipment_monthly",
            "출하량 Gold Smoke의 데이터 계약 버전이 현재 계약과 다릅니다.",
            expected=CONTRACT_VERSION,
            actual=report.get("data_contract_version"),
        )
    if report.get("shipment_gold_version") != SHIPMENT_GOLD_VERSION:
        add_error(
            errors,
            "regional_shipment_monthly",
            "출하량 Gold Smoke의 구현 버전이 현재 버전과 다릅니다.",
            expected=SHIPMENT_GOLD_VERSION,
            actual=report.get("shipment_gold_version"),
        )
    failed_checks = [
        key for key, value in report.get("validation_errors", {}).items() if value
    ]
    if failed_checks:
        add_error(
            errors,
            "regional_shipment_monthly",
            "출하량 Gold Smoke 품질검사에 실패한 항목이 있습니다.",
            failed_checks=failed_checks,
        )
    if not report.get("source_collection_complete"):
        add_error(
            errors,
            "regional_shipment_monthly",
            "대표 1개월 Smoke가 완전한 Bronze 파티션으로 실행되지 않았습니다.",
        )
    incomplete_count = report.get("incomplete_item_month_count", 0)
    if incomplete_count:
        warnings.append(
            {
                "dataset": "regional_shipment_monthly",
                "message": (
                    "Smoke에서 원본 품질 불확실성이 있는 품목·월은 계약값을 NaN으로 "
                    "차단했습니다. 미매핑 산지·미확정 품종·물량 오류를 보완해야 합니다."
                ),
                "incomplete_item_month_count": incomplete_count,
            }
        )
    return {"errors": errors, "warnings": warnings, "summary": summary}


def validate_auction_contract_assets(
    item_master=DEFAULT_ITEM_MASTER,
    region_master=DEFAULT_REGION_MASTER,
    variety_eligibility=DEFAULT_VARIETY_ELIGIBILITY,
    origin_mapping=DEFAULT_ORIGIN_MAPPING,
):
    """경매 Silver·Gold 실행 전에 필요한 계약 기준만 검증한다."""
    errors = []
    warnings = []

    item_rows = read_csv(item_master)
    region_rows = read_csv(region_master)
    variety_rows = read_csv(variety_eligibility)
    origin_rows = read_csv(origin_mapping)

    assert_exact_master(
        item_rows,
        "item_code",
        "item_name",
        EXPECTED_ITEMS,
        "item_master",
        errors,
    )
    assert_exact_master(
        region_rows,
        "region_code",
        "region_name",
        EXPECTED_REGIONS,
        "region_master",
        errors,
    )

    variety_versions = {row["eligibility_version"] for row in variety_rows}
    supported_variety_versions = {
        EXPECTED_ELIGIBILITY_VERSION,
        OPERATIONAL_ELIGIBILITY_VERSION,
    }
    if len(variety_versions) != 1 or not variety_versions <= supported_variety_versions:
        add_error(
            errors,
            "auction_variety_eligibility",
            "지원하는 품종 적격성 버전이 아닙니다.",
            expected=sorted(supported_variety_versions),
            actual=sorted(variety_versions),
        )

    operational_eligibility = variety_versions == {OPERATIONAL_ELIGIBILITY_VERSION}
    if operational_eligibility:
        required_operational_fields = {
            "collection_code",
            "large_class_code",
            "middle_class_code",
            "small_class_code",
            "eligibility_rule",
            "exclusion_reason",
        }
        missing_fields = sorted(required_operational_fields - set(variety_rows[0]))
        if missing_fields:
            add_error(
                errors,
                "auction_variety_eligibility",
                "운영 품종 기준표 필수 컬럼이 없습니다.",
                missing_fields=missing_fields,
            )
        operational_keys = [
            (
                row.get("collection_code", ""),
                row.get("large_class_code", ""),
                row.get("middle_class_code", ""),
                row.get("small_class_code", ""),
            )
            for row in variety_rows
        ]
        if len(operational_keys) != len(set(operational_keys)):
            add_error(
                errors,
                "auction_variety_eligibility",
                "수집분류·대·중·소분류 업무키가 중복됐습니다.",
            )
        for row in variety_rows:
            eligible = row["is_eligible"].lower() == "true"
            status = row["eligibility_status"]
            name = row["small_class_name"]
            rule = row.get("eligibility_rule", "")
            reason = row.get("exclusion_reason", "")
            if eligible != (status == "ELIGIBLE"):
                add_error(
                    errors,
                    "auction_variety_eligibility",
                    "적격 여부와 상태가 서로 다릅니다.",
                    item_code=row["item_code"],
                    small_class_name=name,
                )
            if eligible and reason:
                add_error(
                    errors,
                    "auction_variety_eligibility",
                    "적격 품종에 제외 사유가 있습니다.",
                    item_code=row["item_code"],
                    small_class_name=name,
                )
            if not eligible and not reason:
                add_error(
                    errors,
                    "auction_variety_eligibility",
                    "제외 품종에 제외 사유가 없습니다.",
                    item_code=row["item_code"],
                    small_class_name=name,
                )
            if "수입" in name and status != "EXCLUDED_IMPORT":
                add_error(
                    errors,
                    "auction_variety_eligibility",
                    "이름이 수입인 품종이 수입 제외되지 않았습니다.",
                    item_code=row["item_code"],
                    small_class_name=name,
                )
            if rule == "name_import" and status != "EXCLUDED_IMPORT":
                add_error(
                    errors,
                    "auction_variety_eligibility",
                    "수입 판정 규칙과 상태가 다릅니다.",
                    item_code=row["item_code"],
                    small_class_name=name,
                )
            if rule == "other" and status != "EXCLUDED_OTHER":
                add_error(
                    errors,
                    "auction_variety_eligibility",
                    "기타 판정 규칙과 상태가 다릅니다.",
                    item_code=row["item_code"],
                    small_class_name=name,
                )
            if rule == "policy_processed_code" and status != "EXCLUDED_PROCESSED":
                add_error(
                    errors,
                    "auction_variety_eligibility",
                    "가공품 판정 규칙과 상태가 다릅니다.",
                    item_code=row["item_code"],
                    small_class_name=name,
                )
    else:
        variety_index = {
            (row["item_code"], row["small_class_code"]): row for row in variety_rows
        }
        if len(variety_index) != len(variety_rows):
            add_error(
                errors,
                "auction_variety_eligibility",
                "품목·소분류 코드가 중복됐습니다.",
            )

        for row in variety_rows:
            small_code = row["small_class_code"]
            if small_code == "98" and (
                row["is_eligible"].lower() != "false"
                or row["eligibility_status"] != "EXCLUDED_IMPORT"
            ):
                add_error(
                    errors,
                    "auction_variety_eligibility",
                    "수입 코드 98이 제외되지 않았습니다.",
                    item_code=row["item_code"],
                )
            if small_code == "99" and (
                row["is_eligible"].lower() != "false"
                or row["eligibility_status"] != "EXCLUDED_OTHER"
            ):
                add_error(
                    errors,
                    "auction_variety_eligibility",
                    "기타 코드 99가 제외되지 않았습니다.",
                    item_code=row["item_code"],
                )

        for key, expected_name in REQUIRED_PROCESSED_EXCLUSIONS.items():
            row = variety_index.get(key)
            if row is None:
                add_error(
                    errors,
                    "auction_variety_eligibility",
                    "필수 가공품 제외 코드가 없습니다.",
                    item_code=key[0],
                    small_class_code=key[1],
                )
            elif (
                row["small_class_name"] != expected_name
                or row["is_eligible"].lower() != "false"
                or row["eligibility_status"] != "EXCLUDED_PROCESSED"
            ):
                add_error(
                    errors,
                    "auction_variety_eligibility",
                    "가공품 제외 규칙이 계약과 다릅니다.",
                    item_code=key[0],
                    small_class_code=key[1],
                    actual=row,
                )

    origin_versions = {row["mapping_version"] for row in origin_rows}
    if origin_versions != {EXPECTED_ORIGIN_MAPPING_VERSION}:
        add_error(
            errors,
            "origin_region_mapping",
            "산지 매핑 버전이 계약과 다릅니다.",
            expected=EXPECTED_ORIGIN_MAPPING_VERSION,
            actual=sorted(origin_versions),
        )
    origin_index = {row["origin_code"]: row for row in origin_rows}
    if len(origin_index) != len(origin_rows):
        add_error(errors, "origin_region_mapping", "산지코드가 중복됐습니다.")
    for origin_code, expected_region in CRITICAL_ORIGIN_REGIONS.items():
        row = origin_index.get(origin_code)
        if row is None or row["region_code"] != expected_region:
            add_error(
                errors,
                "origin_region_mapping",
                "세종·광주·전남 핵심 산지 매핑이 계약과 다릅니다.",
                origin_code=origin_code,
                expected_region_code=expected_region,
                actual_region_code=row.get("region_code") if row else None,
            )

    invalid_mapped_regions = [
        row["origin_code"]
        for row in origin_rows
        if row["mapping_status"] == "MAPPED"
        and row["region_code"] not in EXPECTED_REGIONS
    ]
    if invalid_mapped_regions:
        add_error(
            errors,
            "origin_region_mapping",
            "16개 계약 지역 밖으로 연결된 산지가 있습니다.",
            samples=invalid_mapped_regions[:20],
        )

    unmapped_count = sum(
        row["mapping_status"] not in {"MAPPED", "EXCLUDED_FOREIGN"}
        for row in origin_rows
    )
    excluded_foreign_count = sum(
        row["mapping_status"] == "EXCLUDED_FOREIGN" for row in origin_rows
    )
    if unmapped_count:
        warnings.append(
            {
                "dataset": "origin_region_mapping",
                "message": (
                    "미매핑 산지는 Gold에서 0으로 바꾸지 말고 월별 실제 사용량 "
                    "커버리지를 별도로 검사해야 합니다."
                ),
                "unmapped_reference_codes": unmapped_count,
            }
        )

    return {
        "status": "FAIL" if errors else "PASS",
        "errors": errors,
        "warnings": warnings,
        "summary": {
            "item_count": len(item_rows),
            "region_count": len(region_rows),
            "auction_variety_count": len(variety_rows),
            "origin_code_count": len(origin_rows),
            "unmapped_origin_code_count": unmapped_count,
            "excluded_foreign_origin_code_count": excluded_foreign_count,
        },
    }


def validate_full_contract_assets():
    auction_report = validate_auction_contract_assets()
    errors = list(auction_report["errors"])
    warnings = list(auction_report["warnings"])
    shipment_gold_report = validate_shipment_gold_smoke_report()
    errors.extend(shipment_gold_report["errors"])
    warnings.extend(shipment_gold_report["warnings"])

    try:
        price_references = load_price_references()
    except RuntimeError as error:
        add_error(errors, "price_reference", str(error))
        price_references = {
            "cities": [],
            "varieties": [],
            "exclusions": [],
            "markets": [],
        }

    price_city_rows = price_references["cities"]
    assert_exact_master(
        price_city_rows,
        "city_code",
        "city_name",
        EXPECTED_PRICE_CITIES,
        "price_city_master",
        errors,
    )

    price_variety_rows = price_references["varieties"]
    price_exclusion_rows = price_references["exclusions"]
    if not price_variety_rows:
        add_error(errors, "price_variety_mapping", "가격 품종 매핑이 비어 있습니다.")
    if {row["item_code"] for row in price_variety_rows} != set(EXPECTED_ITEMS):
        add_error(
            errors,
            "price_variety_mapping",
            "가격 품종 매핑의 품목 집합이 활성 품목 기준과 다릅니다.",
        )
    if {row["source"] for row in price_variety_rows} != {"retail", "wholesale"}:
        add_error(
            errors,
            "price_variety_mapping",
            "소매·중도매 가격 매핑이 모두 필요합니다.",
        )
    market_rows = price_references["markets"]
    if len(market_rows) != 5 or {row["city_code"] for row in market_rows} != set(
        EXPECTED_PRICE_CITIES
    ):
        add_error(
            errors,
            "wholesale_market_mapping",
            "5개 중도매 조사시장 매핑이 계약과 다릅니다.",
        )

    station_rows = read_csv(DEFAULT_STATION_MAPPING)
    station_index = {row["station_id"]: row for row in station_rows}
    if len(station_index) != len(station_rows):
        add_error(errors, "asos_station_region_mapping", "관측소가 중복됐습니다.")
    station_versions = {row["mapping_version"] for row in station_rows}
    if station_versions != {EXPECTED_STATION_MAPPING_VERSION}:
        add_error(
            errors,
            "asos_station_region_mapping",
            "관측소 매핑 버전이 계약과 다릅니다.",
            expected=EXPECTED_STATION_MAPPING_VERSION,
            actual=sorted(station_versions),
        )
    if len(station_rows) != 97 or any(
        row["mapping_status"] != "MAPPED" for row in station_rows
    ):
        add_error(
            errors,
            "asos_station_region_mapping",
            "검증한 ASOS 97개 관측소가 모두 매핑돼야 합니다.",
            station_count=len(station_rows),
        )
    if {row["region_code"] for row in station_rows} != set(EXPECTED_REGIONS):
        add_error(
            errors,
            "asos_station_region_mapping",
            "ASOS 매핑이 16개 지역을 모두 포함하지 않습니다.",
        )
    for station_id, expected_region in CRITICAL_STATION_REGIONS.items():
        row = station_index.get(station_id)
        if row is None or row["region_code"] != expected_region:
            add_error(
                errors,
                "asos_station_region_mapping",
                "세종·광주·전남 핵심 관측소 매핑이 계약과 다릅니다.",
                station_id=station_id,
                expected_region_code=expected_region,
                actual_region_code=row.get("region_code") if row else None,
            )

    selection_rows = read_csv(DEFAULT_STATION_SELECTION)
    selection_station_ids = {row["station_id"] for row in selection_rows}
    selection_versions = {row["selection_version"] for row in selection_rows}
    if selection_station_ids != set(station_index):
        add_error(
            errors,
            "asos_station_selection",
            "최종 선정 관측소가 지역 매핑 관측소 집합과 다릅니다.",
        )
    if selection_versions != {ASOS_STATION_SELECTION_VERSION}:
        add_error(
            errors,
            "asos_station_selection",
            "ASOS 최종 선정 버전이 계약과 다릅니다.",
            expected=ASOS_STATION_SELECTION_VERSION,
            actual=sorted(selection_versions),
        )
    if len(selection_rows) != 97 or any(
        row["selected_for_mvp"].lower() != "true"
        or row["selection_status"] != "SELECTED"
        for row in selection_rows
    ):
        add_error(
            errors,
            "asos_station_selection",
            "장기 운영·결측률 기준을 통과한 ASOS 97개 관측소가 필요합니다.",
            station_count=len(selection_rows),
        )
    if {row["region_code"] for row in selection_rows} != set(EXPECTED_REGIONS):
        add_error(
            errors,
            "asos_station_selection",
            "최종 선정 관측소가 16개 지역을 모두 포함하지 않습니다.",
        )

    selection_report = json.loads(
        DEFAULT_STATION_SELECTION_REPORT.read_text(encoding="utf-8")
    )
    if (
        selection_report.get("status") != "PASS"
        or selection_report.get("selection_version") != ASOS_STATION_SELECTION_VERSION
        or selection_report.get("selected_station_count") != 97
        or selection_report.get("review_required_station_count") != 0
    ):
        add_error(
            errors,
            "asos_station_selection",
            "ASOS 최종 선정 품질보고서가 현재 계약을 통과하지 않았습니다.",
        )

    forecast_grid_rows = read_csv(DEFAULT_FORECAST_GRID_MAPPING)
    forecast_grid_versions = {
        row["forecast_grid_mapping_version"] for row in forecast_grid_rows
    }
    forecast_grid_keys = {
        (row["region_code"], row["nx"], row["ny"]) for row in forecast_grid_rows
    }
    forecast_grid_source_station_count = sum(
        int(row["source_station_count"]) for row in forecast_grid_rows
    )
    if forecast_grid_versions != {FORECAST_GRID_MAPPING_VERSION}:
        add_error(
            errors,
            "forecast_grid_mapping",
            "단기예보 고정 격자 버전이 계약과 다릅니다.",
            expected=FORECAST_GRID_MAPPING_VERSION,
            actual=sorted(forecast_grid_versions),
        )
    if len(forecast_grid_keys) != len(forecast_grid_rows):
        add_error(
            errors,
            "forecast_grid_mapping",
            "지역·nx·ny 고정 격자가 중복됐습니다.",
        )
    if {row["region_code"] for row in forecast_grid_rows} != set(EXPECTED_REGIONS):
        add_error(
            errors,
            "forecast_grid_mapping",
            "단기예보 고정 격자가 16개 지역을 모두 포함하지 않습니다.",
        )
    if forecast_grid_source_station_count != len(selection_rows):
        add_error(
            errors,
            "forecast_grid_mapping",
            "고정 격자에 연결된 관측소 수가 최종 선정 목록과 다릅니다.",
            expected=len(selection_rows),
            actual=forecast_grid_source_station_count,
        )
    if any(
        not 1 <= int(row["nx"]) <= 149 or not 1 <= int(row["ny"]) <= 253
        for row in forecast_grid_rows
    ):
        add_error(
            errors,
            "forecast_grid_mapping",
            "단기예보 전국 격자 범위를 벗어난 좌표가 있습니다.",
        )
    seoul_grid_rows = [
        row
        for row in forecast_grid_rows
        if "108" in row["source_station_ids"].split("|")
    ]
    if len(seoul_grid_rows) != 1 or (
        seoul_grid_rows[0]["nx"],
        seoul_grid_rows[0]["ny"],
    ) != ("60", "127"):
        add_error(
            errors,
            "forecast_grid_mapping",
            "서울 ASOS 108번의 검증 격자 60·127과 일치하지 않습니다.",
        )

    forecast_grid_report = json.loads(
        DEFAULT_FORECAST_GRID_REPORT.read_text(encoding="utf-8")
    )
    if (
        forecast_grid_report.get("status") != "PASS"
        or forecast_grid_report.get("forecast_grid_mapping_version")
        != FORECAST_GRID_MAPPING_VERSION
        or any(forecast_grid_report.get("validation_errors", {}).values())
    ):
        add_error(
            errors,
            "forecast_grid_mapping",
            "단기예보 고정 격자 품질보고서가 현재 계약을 통과하지 않았습니다.",
        )

    forecast_reports = (
        (
            DEFAULT_SHORT_FORECAST_SILVER_REPORT,
            "short_forecast_silver_version",
            SHORT_FORECAST_SILVER_VERSION,
            318936,
        ),
        (
            DEFAULT_MID_FORECAST_SILVER_REPORT,
            "mid_forecast_silver_version",
            MID_FORECAST_SILVER_VERSION,
            87680,
        ),
        (
            DEFAULT_WEATHER_FORECAST_GOLD_REPORT,
            "weather_forecast_gold_version",
            WEATHER_FORECAST_GOLD_VERSION,
            122752,
        ),
    )
    forecast_pipeline_complete = True
    forecast_report_summary = {}
    for report_path, version_field, expected_version, expected_rows in forecast_reports:
        if not report_path.exists():
            forecast_pipeline_complete = False
            continue
        pipeline_report = json.loads(report_path.read_text(encoding="utf-8"))
        report_name = report_path.stem
        forecast_report_summary[f"{report_name}_status"] = pipeline_report.get("status")
        forecast_report_summary[f"{report_name}_row_count"] = pipeline_report.get(
            "row_count"
        )
        if (
            pipeline_report.get("status") != "PASS"
            or pipeline_report.get(version_field) != expected_version
            or pipeline_report.get("row_count") != expected_rows
            or any(pipeline_report.get("fatal_errors", {}).values())
        ):
            forecast_pipeline_complete = False

    if DEFAULT_WEATHER_FORECAST_HANDOFF_REPORT.exists():
        handoff_report = json.loads(
            DEFAULT_WEATHER_FORECAST_HANDOFF_REPORT.read_text(encoding="utf-8")
        )
        forecast_report_summary["weather_forecast_handoff_status"] = handoff_report.get(
            "status"
        )
        forecast_report_summary["weather_forecast_handoff_row_count"] = (
            handoff_report.get("actual_row_count")
        )
        if (
            handoff_report.get("status") != "PASS"
            or handoff_report.get("actual_row_count") != 122752
            or any(handoff_report.get("fatal_checks", {}).values())
        ):
            forecast_pipeline_complete = False
    else:
        forecast_pipeline_complete = False

    if not forecast_pipeline_complete:
        warnings.append(
            {
                "dataset": "forecast",
                "message": (
                    "단기·중기예보 Silver, 통합 Gold 또는 AI 전달 CSV의 현재 계약 "
                    "검증이 완료되지 않았습니다."
                ),
            }
        )

    if DEFAULT_PRICE_HISTORY_REPORT.exists():
        price_history_report = json.loads(
            DEFAULT_PRICE_HISTORY_REPORT.read_text(encoding="utf-8")
        )
        if (
            price_history_report.get("price_variety_mapping_version")
            != PRICE_VARIETY_MAPPING_VERSION
            or price_history_report.get("status") == "FAIL"
        ):
            warnings.append(
                {
                    "dataset": "price",
                    "message": (
                        "가격 전체 계약 검사가 현재 매핑 버전으로 통과하지 않았습니다. "
                        "전체 Silver 전에 다시 실행해야 합니다."
                    ),
                }
            )
    else:
        warnings.append(
            {
                "dataset": "price",
                "message": "가격 전체 계약 검사 보고서가 없습니다.",
            }
        )

    return {
        "status": "FAIL" if errors else "PASS_WITH_WARNINGS",
        "contract_version": CONTRACT_VERSION,
        "mapping_versions": {
            "auction_variety": EXPECTED_ELIGIBILITY_VERSION,
            "origin_region": EXPECTED_ORIGIN_MAPPING_VERSION,
            "regional_shipment_gold": SHIPMENT_GOLD_VERSION,
            "price_variety": PRICE_VARIETY_MAPPING_VERSION,
            "wholesale_market": WHOLESALE_MARKET_MAPPING_VERSION,
            "asos_station_region": EXPECTED_STATION_MAPPING_VERSION,
            "asos_station_selection": ASOS_STATION_SELECTION_VERSION,
            "forecast_grid": FORECAST_GRID_MAPPING_VERSION,
        },
        "errors": errors,
        "warnings": warnings,
        "summary": {
            **auction_report["summary"],
            **shipment_gold_report["summary"],
            "price_city_count": len(price_city_rows),
            "price_variety_mapping_count": len(price_variety_rows),
            "price_variety_exclusion_count": len(price_exclusion_rows),
            "wholesale_market_mapping_count": len(market_rows),
            "asos_station_count": len(station_rows),
            "asos_region_count": len({row["region_code"] for row in station_rows}),
            "asos_selected_station_count": len(selection_rows),
            "asos_selected_region_count": len(
                {row["region_code"] for row in selection_rows}
            ),
            "forecast_region_grid_count": len(forecast_grid_rows),
            "forecast_grid_region_count": len(
                {row["region_code"] for row in forecast_grid_rows}
            ),
            "forecast_pipeline_complete": forecast_pipeline_complete,
            **forecast_report_summary,
        },
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    report = validate_full_contract_assets()
    write_json(args.report, report)

    print("MVP 데이터 계약 사전검사")
    print("status:", report["status"])
    print("contract version:", report["contract_version"])
    print("summary:", report["summary"])
    print("error count:", len(report["errors"]))
    print("warning count:", len(report["warnings"]))
    print("report:", args.report.resolve())

    if report["errors"]:
        for error in report["errors"]:
            print("ERROR:", error)
        raise RuntimeError("MVP 데이터 계약 사전검사에 실패했습니다.")

    for warning in report["warnings"]:
        print("WARNING:", warning["dataset"], "-", warning["message"])
    print("PASS: 대용량 실행 전 고정 계약 기준을 확인했습니다.")


if __name__ == "__main__":
    main()
