import json

import pytest

from mvp_pipeline.price_source_availability import (
    has_operational_price_rows,
    inspect_operational_price_rows,
    no_operational_price_marker,
    record_no_operational_price,
)


class FakeClient:
    def __init__(self):
        self.directories = []
        self.files = {}

    def mkdirs(self, path):
        self.directories.append(path)

    def create_bytes(self, path, content, overwrite=True):
        self.files[path] = content


SCOPE = [{"price_item_codes": ("211", "245")}]


def payload(retail, wholesale=None, day="20260817"):
    return json.dumps(
        {
            "metadata": {"start_date": day, "end_date": day},
            "retail_rows": retail,
            "wholesale_rows": wholesale or [],
        }
    ).encode("utf-8")


def test_livestock_only_source_is_no_operational_price():
    summary = inspect_operational_price_rows(
        payload([{"item_cd": "4301"}, {"item_cd": "9903"}]),
        SCOPE,
        "2026-08-17",
    )

    assert summary["retail_source_rows"] == 2
    assert summary["retail_operational_rows"] == 0
    assert not has_operational_price_rows(summary)

    client = FakeClient()
    path = record_no_operational_price(client, "/nongdam/prod", summary)
    assert path == no_operational_price_marker("/nongdam/prod", "2026-08-17")
    assert json.loads(client.files[path])["status"] == "NO_OPERATIONAL_PRICE"


def test_operational_wholesale_row_is_not_skipped_when_retail_is_empty():
    summary = inspect_operational_price_rows(
        payload([], [{"item_cd": "211"}]), SCOPE, "2026-08-17"
    )

    assert has_operational_price_rows(summary)


def test_malformed_or_wrong_day_price_source_is_not_silently_skipped():
    with pytest.raises(RuntimeError, match="조사일"):
        inspect_operational_price_rows(payload([], day="20260818"), SCOPE, "2026-08-17")
    with pytest.raises(RuntimeError, match="배열"):
        inspect_operational_price_rows(
            json.dumps(
                {
                    "metadata": {"start_date": "20260817", "end_date": "20260817"},
                    "retail_rows": {},
                    "wholesale_rows": [],
                }
            ).encode(),
            SCOPE,
            "2026-08-17",
        )
