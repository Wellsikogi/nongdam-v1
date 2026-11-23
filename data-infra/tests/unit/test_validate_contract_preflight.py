import csv
import json

from mvp_pipeline.validate_contract_preflight import (
    CRITICAL_ORIGIN_REGIONS,
    EXPECTED_ITEMS,
    EXPECTED_REGIONS,
    REQUIRED_PROCESSED_EXCLUSIONS,
    validate_auction_contract_assets,
    validate_shipment_gold_smoke_report,
)


def write_csv(path, fieldnames, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def build_valid_assets(tmp_path):
    item_master = tmp_path / "item_master.csv"
    region_master = tmp_path / "region_master.csv"
    eligibility = tmp_path / "eligibility.csv"
    origin_mapping = tmp_path / "origin.csv"

    write_csv(
        item_master,
        ("item_code", "item_name"),
        [
            {"item_code": code, "item_name": name}
            for code, name in EXPECTED_ITEMS.items()
        ],
    )
    write_csv(
        region_master,
        ("region_code", "region_name"),
        [
            {"region_code": code, "region_name": name}
            for code, name in EXPECTED_REGIONS.items()
        ],
    )

    variety_rows = [
        {
            "item_code": item_code,
            "small_class_code": small_code,
            "small_class_name": name,
            "eligibility_status": "EXCLUDED_PROCESSED",
            "is_eligible": "false",
            "eligibility_version": "mvp_auction_variety_v3",
        }
        for (item_code, small_code), name in REQUIRED_PROCESSED_EXCLUSIONS.items()
    ]
    variety_rows.extend(
        [
            {
                "item_code": item_code,
                "small_class_code": "98",
                "small_class_name": f"{item_name}(수입)",
                "eligibility_status": "EXCLUDED_IMPORT",
                "is_eligible": "false",
                "eligibility_version": "mvp_auction_variety_v3",
            }
            for item_code, item_name in EXPECTED_ITEMS.items()
        ]
    )
    variety_rows.extend(
        [
            {
                "item_code": item_code,
                "small_class_code": "99",
                "small_class_name": "기타",
                "eligibility_status": "EXCLUDED_OTHER",
                "is_eligible": "false",
                "eligibility_version": "mvp_auction_variety_v3",
            }
            for item_code in EXPECTED_ITEMS
        ]
    )
    write_csv(
        eligibility,
        (
            "item_code",
            "small_class_code",
            "small_class_name",
            "eligibility_status",
            "is_eligible",
            "eligibility_version",
        ),
        variety_rows,
    )

    write_csv(
        origin_mapping,
        (
            "origin_code",
            "region_code",
            "mapping_status",
            "mapping_version",
        ),
        [
            {
                "origin_code": code,
                "region_code": region,
                "mapping_status": "MAPPED",
                "mapping_version": "mvp_origin_region_v2",
            }
            for code, region in CRITICAL_ORIGIN_REGIONS.items()
        ],
    )
    return item_master, region_master, eligibility, origin_mapping


def test_auction_contract_preflight_passes_valid_assets(tmp_path):
    paths = build_valid_assets(tmp_path)

    report = validate_auction_contract_assets(*paths)

    assert report["status"] == "PASS"
    assert report["errors"] == []


def test_auction_contract_preflight_rejects_import_as_eligible(tmp_path):
    paths = build_valid_assets(tmp_path)
    eligibility = paths[2]
    rows = list(csv.DictReader(eligibility.open(encoding="utf-8")))
    rows[-8]["is_eligible"] = "true"
    rows[-8]["eligibility_status"] = "ELIGIBLE"
    write_csv(eligibility, rows[0].keys(), rows)

    report = validate_auction_contract_assets(*paths)

    assert report["status"] == "FAIL"
    assert any("수입 코드 98" in error["message"] for error in report["errors"])


def test_operational_eligibility_uses_full_classification_key_and_name_semantics(
    tmp_path,
):
    paths = build_valid_assets(tmp_path)
    eligibility = paths[2]
    fieldnames = (
        "collection_code",
        "item_code",
        "large_class_code",
        "middle_class_code",
        "small_class_code",
        "small_class_name",
        "eligibility_status",
        "is_eligible",
        "exclusion_reason",
        "eligibility_rule",
        "eligibility_version",
    )
    write_csv(
        eligibility,
        fieldnames,
        [
            {
                "collection_code": "CABBAGE",
                "item_code": "CABBAGE",
                "large_class_code": "10",
                "middle_class_code": "01",
                "small_class_code": "01",
                "small_class_name": "봄배추",
                "eligibility_status": "ELIGIBLE",
                "is_eligible": "true",
                "exclusion_reason": "",
                "eligibility_rule": "all_domestic_fresh",
                "eligibility_version": "operational_auction_variety_v1",
            },
            {
                "collection_code": "CABBAGE_YOUNG",
                "item_code": "CABBAGE",
                "large_class_code": "10",
                "middle_class_code": "02",
                "small_class_code": "01",
                "small_class_name": "얼갈이배추(일반)",
                "eligibility_status": "ELIGIBLE",
                "is_eligible": "true",
                "exclusion_reason": "",
                "eligibility_rule": "explicit_inclusion",
                "eligibility_version": "operational_auction_variety_v1",
            },
            {
                "collection_code": "TOMATO",
                "item_code": "TOMATO",
                "large_class_code": "08",
                "middle_class_code": "03",
                "small_class_code": "98",
                "small_class_name": "티와이토마시아",
                "eligibility_status": "ELIGIBLE",
                "is_eligible": "true",
                "exclusion_reason": "",
                "eligibility_rule": "all_domestic_fresh",
                "eligibility_version": "operational_auction_variety_v1",
            },
        ],
    )

    report = validate_auction_contract_assets(*paths)

    assert report["status"] == "PASS"
    assert report["errors"] == []


def test_shipment_gold_smoke_report_passes_current_contract(tmp_path):
    report_path = tmp_path / "shipment-gold.json"
    report_path.write_text(
        json.dumps(
            {
                "status": "PASS_WITH_WARNINGS",
                "data_contract_version": "v0.2",
                "shipment_gold_version": "mvp_regional_shipment_v4",
                "source_collection_complete": True,
                "incomplete_item_month_count": 1,
                "validation_errors": {"unknown_as_zero_count": 0},
            }
        ),
        encoding="utf-8",
    )

    result = validate_shipment_gold_smoke_report(report_path)

    assert result["errors"] == []
    assert len(result["warnings"]) == 1
    assert result["summary"]["shipment_gold_smoke_status"] == "PASS_WITH_WARNINGS"


def test_shipment_gold_smoke_report_rejects_stale_or_failed_result(tmp_path):
    report_path = tmp_path / "shipment-gold.json"
    report_path.write_text(
        json.dumps(
            {
                "data_contract_version": "v0.1",
                "shipment_gold_version": "old-version",
                "source_collection_complete": False,
                "validation_errors": {"unknown_as_zero_count": 1},
            }
        ),
        encoding="utf-8",
    )

    result = validate_shipment_gold_smoke_report(report_path)

    assert len(result["errors"]) == 4
