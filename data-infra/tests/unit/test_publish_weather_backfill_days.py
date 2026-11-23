import json
from datetime import date

import pytest

from mvp_pipeline.publish_weather_backfill_days import (
    LEGACY_SHORT_D123_FILE_COUNT,
    component_destinations,
    iter_dates,
    validate_existing_manifest,
)


class FakeClient:
    def __init__(self, manifests=None):
        self.manifests = manifests or {}

    def exists(self, path):
        return path in self.manifests

    def open_bytes(self, path):
        return json.dumps(self.manifests[path]).encode("utf-8")


def test_iter_dates_crosses_month_boundary():
    assert list(iter_dates(date(2024, 2, 28), date(2024, 3, 1))) == [
        date(2024, 2, 28),
        date(2024, 2, 29),
        date(2024, 3, 1),
    ]


def test_component_destinations_follow_weather_contract():
    paths = component_destinations(date(2025, 4, 20), "/nongdam/dev")

    assert paths["asos"].endswith("/asos/date=2025-04-19")
    assert paths["short_d12"].endswith("/short_forecast/issue=2025042008")
    assert paths["short_d3"].endswith("/short_forecast/issue=2025042023")
    assert paths["mid"].endswith("/mid_forecast/issue=2025042006")


def test_existing_manifest_requires_matching_destination_and_file_count():
    destination = "/nongdam/dev/bronze/weather/asos/date=2025-04-19"
    manifest_path = f"{destination}/_upload_manifest.json"
    client = FakeClient(
        {
            manifest_path: {
                "destination": destination,
                "file_count": 97,
            }
        }
    )

    assert validate_existing_manifest(client, destination, 97) == 97
    assert validate_existing_manifest(client, destination + "-missing", 97) is None

    with pytest.raises(RuntimeError, match="파일 수"):
        validate_existing_manifest(client, destination, 96)


def test_existing_manifest_accepts_copied_dev_to_prod_destination():
    destination = "/nongdam/prod/bronze/weather/asos/date=2025-04-19"
    manifest_path = f"{destination}/_upload_manifest.json"
    client = FakeClient(
        {
            manifest_path: {
                "destination": "/nongdam/dev/bronze/weather/asos/date=2025-04-19",
                "file_count": 97,
            }
        }
    )

    assert validate_existing_manifest(client, destination, 97) == 97


def test_verified_legacy_short_d123_manifest_is_read_compatible():
    destination = "/nongdam/dev/bronze/weather/short_forecast/issue=2025042008"
    manifest_path = f"{destination}/_upload_manifest.json"
    legacy_files = [{} for _ in range(LEGACY_SHORT_D123_FILE_COUNT)]
    client = FakeClient(
        {
            manifest_path: {
                "source": "data/mvp/bronze/weather/short_forecast_grid/issue=2025042008",
                "destination": destination,
                "file_count": LEGACY_SHORT_D123_FILE_COUNT,
                "verification_enabled": True,
                "verified_file_count": LEGACY_SHORT_D123_FILE_COUNT,
                "files": legacy_files,
            }
        }
    )

    assert (
        validate_existing_manifest(
            client,
            destination,
            201,
            accepted_legacy_file_counts=(LEGACY_SHORT_D123_FILE_COUNT,),
        )
        == LEGACY_SHORT_D123_FILE_COUNT
    )


def test_unverified_legacy_short_manifest_is_rejected():
    destination = "/nongdam/dev/bronze/weather/short_forecast/issue=2025042008"
    manifest_path = f"{destination}/_upload_manifest.json"
    client = FakeClient(
        {
            manifest_path: {
                "source": "data/mvp/bronze/weather/short_forecast_grid/issue=2025042008",
                "destination": destination,
                "file_count": LEGACY_SHORT_D123_FILE_COUNT,
                "verification_enabled": False,
                "verified_file_count": 0,
                "files": [],
            }
        }
    )

    with pytest.raises(RuntimeError, match="검증되지 않은 레거시"):
        validate_existing_manifest(
            client,
            destination,
            201,
            accepted_legacy_file_counts=(LEGACY_SHORT_D123_FILE_COUNT,),
        )
