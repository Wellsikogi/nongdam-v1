import importlib.util
from pathlib import Path

from pyspark import StorageLevel

MODULE_PATH = (
    Path(__file__).resolve().parents[2] / "spark-jobs" / "build_auction_silver.py"
)
SPEC = importlib.util.spec_from_file_location("build_auction_silver", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_backfill_can_persist_intermediate_rows_on_disk_only():
    assert MODULE.resolve_storage_level("DISK_ONLY") == StorageLevel.DISK_ONLY


def test_daily_default_keeps_memory_and_disk_storage():
    assert MODULE.resolve_storage_level("MEMORY_AND_DISK") == (
        StorageLevel.MEMORY_AND_DISK
    )
