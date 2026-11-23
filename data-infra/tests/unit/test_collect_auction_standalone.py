import csv
import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest
import requests

SCRIPT_PATH = (
    Path(__file__).resolve().parents[2] / "scripts" / "collect_auction_standalone.py"
)
SPEC = importlib.util.spec_from_file_location(
    "collect_auction_standalone",
    SCRIPT_PATH,
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_assignments_cover_only_remaining_months_without_overlap():
    assigned = [
        start.strftime("%Y-%m")
        for worker, ranges in MODULE.ASSIGNMENTS.items()
        if worker in "ABCDEF"
        for start, _ in MODULE.iter_month_ranges(ranges)
    ]

    assert len(assigned) == 27
    assert len(set(assigned)) == 27
    assert set(assigned).isdisjoint(MODULE.COMPLETED_MONTHS)
    assert set(assigned) | MODULE.COMPLETED_MONTHS == {
        f"{year}-{month:02d}"
        for year in (2023, 2024, 2025, 2026)
        for month in range(1, 13)
        if date(year, month, 1) >= date(2023, 8, 1)
        and date(year, month, 1) <= date(2026, 7, 1)
    }

    prior_year = [
        start.strftime("%Y-%m")
        for start, _ in MODULE.iter_month_ranges(MODULE.ASSIGNMENTS["Y2022"])
    ]
    assert prior_year == [f"2022-{month:02d}" for month in range(1, 13)]


def test_static_contract_has_33_markets_and_32_additional_collections():
    assert len(MODULE.MARKETS) == 33
    assert len(MODULE.COLLECTIONS) == 32
    assert {row[0] for row in MODULE.COLLECTIONS}.isdisjoint(
        {"CABBAGE", "APPLE", "ONION", "STRAWBERRY"}
    )
    assert "CABBAGE_YOUNG" in {row[0] for row in MODULE.COLLECTIONS}


def test_embedded_references_match_historical_repository_contract():
    data_infra = Path(__file__).resolve().parents[2]
    with (data_infra / "config" / "auction_market_master.csv").open(
        encoding="utf-8", newline=""
    ) as file:
        expected_markets = {
            (row["market_code"], row["market_name"])
            for row in csv.DictReader(file)
            if row["is_active"].lower() == "true"
        }
    with (data_infra / "config" / "auction_collection_scope.csv").open(
        encoding="utf-8", newline=""
    ) as file:
        collection_rows = list(csv.DictReader(file))
        expected_collections = {row["collection_code"] for row in collection_rows}
        inactive_collections = {
            row["collection_code"]
            for row in collection_rows
            if row["is_active"].lower() != "true"
        }

    assert set(MODULE.MARKETS) == expected_markets
    assert {row[0] for row in MODULE.COLLECTIONS} == expected_collections - {
        "CABBAGE",
        "APPLE",
        "ONION",
        "STRAWBERRY",
    }
    assert inactive_collections == {"SESAME"}


def test_worker_b_partition_count():
    # 4개월 × 33개 시장 × 추가 수집분류 32개
    assert len(list(MODULE.iter_expected_partitions("B"))) == 4 * 33 * 32


def test_personal_2022_partition_count():
    # 12개월 × 33개 시장 × 기존 4품목을 제외한 추가 수집분류 32개
    assert len(list(MODULE.iter_expected_partitions("Y2022"))) == 12 * 33 * 32


def test_2022_team_assignments_cover_only_remaining_partitions_without_overlap():
    bounds = MODULE.Y2022_TEAM_PARTITION_BOUNDS
    covered = [
        index
        for worker in ("Y22A", "Y22B", "Y22C", "Y22D", "Y22E", "Y22F")
        for index in range(bounds[worker][0], bounds[worker][1] + 1)
    ]

    assert covered == list(range(4628, 12673))
    assert len(covered) == 8045
    assert len(set(covered)) == 8045


def test_2022_team_assignment_partition_counts_are_balanced():
    counts = [
        len(list(MODULE.iter_expected_partitions(worker)))
        for worker in ("Y22A", "Y22B", "Y22C", "Y22D", "Y22E", "Y22F")
    ]

    assert counts == [1341, 1341, 1341, 1341, 1341, 1340]
    assert max(counts) - min(counts) <= 1


def test_2022_team_assignments_match_canonical_partition_slices():
    canonical = list(MODULE.iter_expected_partitions("Y2022"))
    for worker, (start, end) in MODULE.Y2022_TEAM_PARTITION_BOUNDS.items():
        assigned = list(MODULE.iter_expected_partitions(worker))
        assert assigned == canonical[start - 1 : end]


def test_atomic_file_can_be_resumed_and_hash_verified(tmp_path):
    expected = next(MODULE.iter_expected_partitions("A"))
    path = MODULE.output_path(
        tmp_path,
        expected["request_start"],
        expected["market_code"],
        expected["collection_code"],
    )
    payload = {"metadata": {"total_count": 0}, "rows": []}

    MODULE.write_payload_atomic(path, payload, expected)

    assert MODULE.completed_partition(path, expected)
    assert MODULE.completed_partition(path, expected, verify_hash=True)

    path.write_text("corrupted", encoding="utf-8")

    assert not MODULE.completed_partition(path, expected)


def test_existing_project_partition_is_adopted(tmp_path):
    expected = next(MODULE.iter_expected_partitions("A"))
    path = MODULE.output_path(
        tmp_path,
        expected["request_start"],
        expected["market_code"],
        expected["collection_code"],
    )
    collection = expected["collection"]
    payload = {
        "metadata": {
            "request_start_date": str(expected["request_start"]),
            "request_end_date": str(expected["request_end"]),
            "market_code": expected["market_code"],
            "collection_code": collection["collection_code"],
            "auction_lclsf_cd": collection["auction_lclsf_cd"],
            "auction_mclsf_cd": collection["auction_mclsf_cd"],
            "total_count": 0,
        },
        "rows": [],
    }
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(payload), encoding="utf-8")

    assert MODULE.adopt_existing_partition(path, expected)
    assert MODULE.completed_partition(path, expected, verify_hash=True)


def test_quota_service_error_is_detected():
    payload = {
        "OpenAPI_ServiceResponse": {
            "cmmMsgHeader": {
                "returnReasonCode": "22",
                "returnAuthMsg": "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR",
            }
        }
    }

    with pytest.raises(MODULE.DailyQuotaExceeded):
        MODULE.parse_api_payload(payload)


def test_network_error_does_not_expose_service_key():
    expected = next(MODULE.iter_expected_partitions("A"))
    secret = "do-not-leak-this-service-key"

    class FailingSession:
        def get(self, *args, **kwargs):
            raise requests.exceptions.ConnectionError(
                f"connection failed: https://example.test?serviceKey={secret}"
            )

    with pytest.raises(MODULE.ApiResponseError) as raised:
        MODULE.fetch_page(FailingSession(), secret, expected, 1)

    assert secret not in str(raised.value)
    assert raised.value.__cause__ is None


def test_http_quota_response_is_detected_before_generic_http_error():
    expected = next(MODULE.iter_expected_partitions("A"))

    class QuotaResponse:
        status_code = 403

        @staticmethod
        def json():
            return {
                "OpenAPI_ServiceResponse": {
                    "cmmMsgHeader": {
                        "returnReasonCode": "22",
                        "returnAuthMsg": (
                            "LIMITED_NUMBER_OF_SERVICE_REQUESTS_EXCEEDS_ERROR"
                        ),
                    }
                }
            }

    class QuotaSession:
        @staticmethod
        def get(*args, **kwargs):
            return QuotaResponse()

    with pytest.raises(MODULE.DailyQuotaExceeded):
        MODULE.fetch_page(QuotaSession(), "secret", expected, 1)
