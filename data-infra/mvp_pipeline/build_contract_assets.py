"""AI 전달용 기준정보와 내부 매핑 CSV를 생성한다."""

import csv
import sys
from pathlib import Path

from mvp_pipeline.contracts import (
    PRICE_CITIES,
    PRICE_VARIETY_EXCLUSIONS,
    PRICE_VARIETY_MAPPINGS,
    REGIONS,
    WHOLESALE_MARKET_MAPPINGS,
)
from mvp_pipeline.reference_data import load_operational_item_scope


def configure_utf8_stdio():
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name)
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="strict")


def write_csv(path, rows, fieldnames):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main():
    configure_utf8_stdio()
    output_root = Path("data/mvp")
    active_items = load_operational_item_scope()

    item_rows = [
        {
            "item_code": row["item_code"],
            "item_name": row["item_name"],
        }
        for row in active_items
    ]
    for output_layer in ("gold", "handoff"):
        write_csv(
            output_root / output_layer / "item_master.csv",
            item_rows,
            ("item_code", "item_name"),
        )
        write_csv(
            output_root / output_layer / "region_master.csv",
            REGIONS,
            ("region_code", "region_name"),
        )
    write_csv(
        output_root / "reference" / "price_city_master.csv",
        PRICE_CITIES,
        ("city_code", "city_name"),
    )
    write_csv(
        output_root / "reference" / "price_variety_mapping.csv",
        PRICE_VARIETY_MAPPINGS,
        tuple(PRICE_VARIETY_MAPPINGS[0].keys()),
    )
    write_csv(
        output_root / "reference" / "price_variety_exclusion.csv",
        PRICE_VARIETY_EXCLUSIONS,
        tuple(PRICE_VARIETY_EXCLUSIONS[0].keys()),
    )
    write_csv(
        output_root / "reference" / "wholesale_market_mapping.csv",
        WHOLESALE_MARKET_MAPPINGS,
        tuple(WHOLESALE_MARKET_MAPPINGS[0].keys()),
    )

    print("PASS: MVP 기준정보와 가격 매핑 CSV를 생성했습니다.")
    print("output root:", output_root.resolve())
    print("item rows:", len(item_rows))
    print("region rows:", len(REGIONS))
    print("price city rows:", len(PRICE_CITIES))
    print("price variety mapping rows:", len(PRICE_VARIETY_MAPPINGS))
    print("price variety exclusion rows:", len(PRICE_VARIETY_EXCLUSIONS))
    print("wholesale market mapping rows:", len(WHOLESALE_MARKET_MAPPINGS))


if __name__ == "__main__":
    main()
