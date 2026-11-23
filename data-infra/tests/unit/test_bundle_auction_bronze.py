import json

import pytest

from mvp_pipeline.bundle_auction_bronze import (
    audit_auction_bronze_partitions,
    bundle_auction_bronze,
)


def write_partition(root, market, collection, rows=None, **metadata_overrides):
    rows = rows if rows is not None else [{"value": f"{market}-{collection}"}]
    metadata = {
        "market_code": market,
        "collection_code": collection,
        "item_code": collection,
        "total_count": len(rows),
    }
    metadata.update(metadata_overrides)
    path = root / f"market={market}" / f"item={collection}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"metadata": metadata, "rows": rows}, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def test_bundle_reduces_item_files_to_one_file_per_market(tmp_path):
    source = tmp_path / "bronze" / "auction" / "date=2026-09-04"
    output = tmp_path / "runtime" / "auction_bundled" / "date=2026-09-04"
    for market in ("110001", "210001"):
        for collection in ("APPLE", "CABBAGE"):
            write_partition(source, market, collection)

    report = bundle_auction_bronze(
        source,
        output,
        expected_market_codes=("110001", "210001"),
        expected_collection_codes=("APPLE", "CABBAGE"),
    )

    assert report["status"] == "PASS"
    assert report["source_file_count"] == 4
    assert report["bundle_file_count"] == 2
    assert report["file_count_reduction_ratio"] == pytest.approx(0.5)
    assert report["row_count"] == 4
    bundled = json.loads(
        (output / "market=110001" / "auction.json").read_text(encoding="utf-8")
    )
    assert [row["metadata"]["collection_code"] for row in bundled] == [
        "APPLE",
        "CABBAGE",
    ]


def test_bundle_rejects_missing_partition_before_writing(tmp_path):
    source = tmp_path / "bronze" / "auction" / "date=2026-09-04"
    output = tmp_path / "runtime" / "auction_bundled" / "date=2026-09-04"
    write_partition(source, "110001", "APPLE")

    with pytest.raises(RuntimeError, match="missing_count=1"):
        bundle_auction_bronze(
            source,
            output,
            expected_market_codes=("110001",),
            expected_collection_codes=("APPLE", "CABBAGE"),
        )

    assert not output.exists()


def test_bundle_rejects_metadata_that_disagrees_with_path(tmp_path):
    source = tmp_path / "bronze" / "auction" / "date=2026-09-04"
    output = tmp_path / "runtime" / "auction_bundled" / "date=2026-09-04"
    write_partition(
        source,
        "110001",
        "APPLE",
        market_code="210001",
    )

    with pytest.raises(RuntimeError, match="시장코드가 경로와 다릅니다"):
        bundle_auction_bronze(
            source,
            output,
            expected_market_codes=("110001",),
            expected_collection_codes=("APPLE",),
        )


def test_partition_audit_preserves_market_collection_file_layout(tmp_path):
    source = tmp_path / "bronze" / "auction" / "date=2026-09-04"
    for market in ("110001", "210001"):
        for collection in ("APPLE", "CABBAGE"):
            write_partition(source, market, collection)

    report = audit_auction_bronze_partitions(
        source,
        expected_market_codes=("110001", "210001"),
        expected_collection_codes=("APPLE", "CABBAGE"),
    )

    assert report["status"] == "PASS"
    assert report["layout"] == "MARKET_COLLECTION_FILES"
    assert report["source_file_count"] == 4
    assert report["row_count"] == 4
    assert set(report["market_row_counts"]) == {"110001", "210001"}
