import csv
from pathlib import Path

import pytest

from mvp_pipeline.contracts import (
    PRICE_CITIES,
    PRICE_VARIETY_EXCLUSIONS,
    PRICE_VARIETY_MAPPINGS,
    WHOLESALE_MARKET_MAPPINGS,
)
from mvp_pipeline.price_reference import load_price_references


def write_reference(path, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def reference_paths(tmp_path):
    paths = {
        "item_config": Path(__file__).resolve().parents[2]
        / "config"
        / "item_source_mapping.csv",
    }
    for argument, filename, rows in (
        ("city_master", "price_city_master.csv", PRICE_CITIES),
        ("variety_mapping", "price_variety_mapping.csv", PRICE_VARIETY_MAPPINGS),
        (
            "variety_exclusion",
            "price_variety_exclusion.csv",
            PRICE_VARIETY_EXCLUSIONS,
        ),
        (
            "wholesale_market_mapping",
            "wholesale_market_mapping.csv",
            WHOLESALE_MARKET_MAPPINGS,
        ),
    ):
        path = tmp_path / filename
        write_reference(path, rows)
        paths[argument] = path
    return paths


def test_current_price_references_match_active_mvp_scope(reference_paths):
    references = load_price_references(**reference_paths)

    assert {row["item_code"] for row in references["items"]} == {
        "CABBAGE",
        "ONION",
        "APPLE",
        "STRAWBERRY",
    }
    assert {row["city_code"] for row in references["cities"]} == {
        "1101",
        "2100",
        "2200",
        "2401",
        "2501",
    }
    assert len(references["markets"]) == 5
    assert {
        (row["source"], row["price_variety_cd"])
        for row in references["exclusions"]
        if row["item_code"] == "ONION"
    } == {("retail", "02"), ("wholesale", "02")}


def test_price_reference_rejects_mapping_and_exclusion_overlap(
    tmp_path, reference_paths
):
    exclusion = tmp_path / "exclusion.csv"
    write_reference(
        exclusion,
        [dict(PRICE_VARIETY_MAPPINGS[0], exclusion_reason="test")],
    )

    with pytest.raises(RuntimeError, match="동시에"):
        load_price_references(**(reference_paths | {"variety_exclusion": exclusion}))
