import json
from pathlib import Path

from mvp_pipeline.publish_auction_backfill_months import (
    inspect_month,
    publish_ready_months,
)


class FakeClient:
    def __init__(self, existing=()):
        self.existing = set(existing)
        self.created_files = []
        self.created_bytes = []

    def exists(self, path):
        return path in self.existing

    def mkdirs(self, path):
        pass

    def create_file(self, local_path, hdfs_path, overwrite=True):
        self.created_files.append((Path(local_path).name, hdfs_path))

    def create_bytes(self, hdfs_path, content, overwrite=True):
        self.created_bytes.append((hdfs_path, content))


def write_partition(root, year, month, market, collection):
    path = (
        root
        / f"year={year}"
        / f"month={month}"
        / f"market={market}"
        / f"item={collection}.json"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "metadata": {
            "market_code": market,
            "collection_code": collection,
            "total_count": 1,
        },
        "rows": [{"value": f"{market}-{collection}"}],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_incomplete_month_is_pending_and_never_uploaded(tmp_path):
    input_root = tmp_path / "bronze" / "auction"
    write_partition(input_root, "2026", "08", "110001", "APPLE")
    client = FakeClient()

    report = publish_ready_months(
        input_root,
        tmp_path / "runtime" / "bundled",
        tmp_path / "quality" / "auction_backfill",
        start_month=(2026, 8),
        end_month=(2026, 8),
        market_codes=("110001",),
        collection_codes=("APPLE", "CABBAGE"),
        client=client,
        hdfs_root="/nongdam/dev",
    )

    assert report["status_counts"]["PENDING"] == 1
    assert report["months"][0]["missing_partition_count"] == 1
    assert not client.created_files
    assert not client.created_bytes


def test_complete_month_publishes_collection_files_and_manifest_last(tmp_path):
    input_root = tmp_path / "bronze" / "auction"
    for market in ("110001", "210001"):
        for collection in ("APPLE", "CABBAGE"):
            write_partition(input_root, "2026", "08", market, collection)
    client = FakeClient()

    report = publish_ready_months(
        input_root,
        tmp_path / "runtime" / "bundled",
        tmp_path / "quality" / "auction_backfill",
        start_month=(2026, 8),
        end_month=(2026, 8),
        market_codes=("110001", "210001"),
        collection_codes=("APPLE", "CABBAGE"),
        client=client,
        hdfs_root="/nongdam/dev",
    )

    month = report["months"][0]
    assert month["status"] == "PUBLISHED"
    assert month["source_row_count"] == 4
    assert month["source_file_count"] == 4
    assert month["uploaded_file_count"] == 4
    assert month["published_layout"] == "MARKET_COLLECTION_FILES"
    assert {row[0] for row in client.created_files} == {
        "item=APPLE.json",
        "item=CABBAGE.json",
        "partition_report.json",
    }
    manifest_paths = [path for path, _ in client.created_bytes]
    assert (
        "/nongdam/dev/bronze/auction/year=2026/month=08/backfill/"
        "format=collection_v1/_upload_manifest.json" in manifest_paths
    )
    assert manifest_paths[-1].endswith(
        "/bronze/auction/year=2026/month=08/backfill/"
        "format=collection_v1/_upload_manifest.json"
    )


def test_existing_completion_manifest_skips_republish(tmp_path):
    input_root = tmp_path / "bronze" / "auction"
    write_partition(input_root, "2026", "08", "110001", "APPLE")
    manifest = (
        "/nongdam/dev/bronze/auction/year=2026/month=08/backfill/"
        "format=collection_v1/_upload_manifest.json"
    )
    client = FakeClient(existing=(manifest,))

    report = publish_ready_months(
        input_root,
        tmp_path / "runtime" / "bundled",
        tmp_path / "quality" / "auction_backfill",
        start_month=(2026, 8),
        end_month=(2026, 8),
        market_codes=("110001",),
        collection_codes=("APPLE",),
        client=client,
        hdfs_root="/nongdam/dev",
    )

    assert report["months"][0]["status"] == "ALREADY_PUBLISHED"
    assert not client.created_files


def test_scan_only_marks_complete_month_ready_without_hdfs(tmp_path):
    input_root = tmp_path / "bronze" / "auction"
    write_partition(input_root, "2026", "08", "110001", "APPLE")

    report = publish_ready_months(
        input_root,
        tmp_path / "runtime" / "bundled",
        tmp_path / "quality" / "auction_backfill",
        start_month=(2026, 8),
        end_month=(2026, 8),
        market_codes=("110001",),
        collection_codes=("APPLE",),
        client=None,
        hdfs_root="/nongdam/dev",
        scan_only=True,
    )

    assert report["months"][0]["status"] == "READY"
    assert not (tmp_path / "runtime" / "bundled").exists()


def test_collection_publish_does_not_create_or_remove_bundle(tmp_path):
    input_root = tmp_path / "bronze" / "auction"
    bundle_root = tmp_path / "runtime" / "bundled"
    write_partition(input_root, "2026", "08", "110001", "APPLE")

    report = publish_ready_months(
        input_root,
        bundle_root,
        tmp_path / "quality" / "auction_backfill",
        start_month=(2026, 8),
        end_month=(2026, 8),
        market_codes=("110001",),
        collection_codes=("APPLE",),
        client=FakeClient(),
        hdfs_root="/nongdam/dev",
        cleanup_bundles=True,
    )

    assert report["months"][0]["bundle_cleaned_up"] is False
    assert not (bundle_root / "year=2026" / "month=08").exists()


def test_inspect_missing_month_reports_all_expected_partitions(tmp_path):
    report = inspect_month(
        tmp_path / "missing",
        expected_keys={("110001", "APPLE"), ("210001", "APPLE")},
    )

    assert report["is_complete"] is False
    assert report["actual_partition_count"] == 0
    assert report["missing_partition_count"] == 2
