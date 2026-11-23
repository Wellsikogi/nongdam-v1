import gzip
import json
import tarfile

import pytest

from mvp_pipeline.raw_bundle import (
    bundle_archive,
    bundle_jsonl,
    compact_month,
    daily_paths,
    is_unit_complete,
    monthly_paths,
)


def _auction_payload(day, rows, total_count=None):
    return {
        "metadata": {
            "settlement_date": day,
            "market_code": "110001",
            "collection_code": "POTATO",
            "total_count": len(rows) if total_count is None else total_count,
            "collected_at": "2026-10-20T05:30:00+09:00",
        },
        "rows": rows,
    }


def _stage_auction(tmp_path, day, payload):
    path = tmp_path / "staging" / f"date={day}" / "market=110001" / "item=POTATO.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _bundle_auction(tmp_path, day):
    data, manifest = daily_paths(tmp_path / "raw", "auction", day)
    return bundle_jsonl(
        "auction",
        tmp_path / "staging",
        [f"date={day}"],
        data,
        manifest,
        unit={"date": day},
    )


def test_daily_and_monthly_jsonl_keep_original_values(tmp_path):
    _stage_auction(
        tmp_path, "2026-10-01", _auction_payload("2026-10-01", [{"grd_cd": "04"}])
    )
    _stage_auction(
        tmp_path,
        "2026-10-02",
        _auction_payload("2026-10-02", [{"grd_cd": "11", "qty": None}, {"grd_cd": ""}]),
    )
    _bundle_auction(tmp_path, "2026-10-01")
    _bundle_auction(tmp_path, "2026-10-02")

    manifest = compact_month(tmp_path / "raw", "auction", "2026-10", delete_daily=True)

    data, _ = monthly_paths(tmp_path / "raw", "auction", "2026-10")
    with gzip.open(data, "rt", encoding="utf-8") as file:
        rows = [json.loads(line) for line in file]
    assert [row["grd_cd"] for row in rows] == ["04", "11", ""]
    assert rows[1]["qty"] is None
    assert rows[0]["_market_code"] == "110001"
    assert manifest["row_count"] == 3
    assert not list((tmp_path / "raw" / "daily").rglob("*.gz"))
    assert is_unit_complete(tmp_path / "raw", "auction", "2026-10-02")


def test_jsonl_rejects_row_count_mismatch(tmp_path):
    _stage_auction(
        tmp_path,
        "2026-10-01",
        _auction_payload("2026-10-01", [{"a": "1"}], total_count=2),
    )
    with pytest.raises(RuntimeError, match="행 수"):
        _bundle_auction(tmp_path, "2026-10-01")


def test_archive_keeps_original_bytes(tmp_path):
    base = tmp_path / "staging"
    member = "issue=2026100108/valid_date=20261002/tmef=2026100200_variable=PCP.txt"
    content = b" -99.00,    1.50,\n"
    (base / member).parent.mkdir(parents=True)
    (base / member).write_bytes(content)
    (base / "issue=2026100108" / "manifest.json").write_text("{}", encoding="utf-8")
    data, manifest = daily_paths(tmp_path / "raw", "short_forecast", "2026-10-01", "08")

    bundle_archive(
        "short_forecast",
        base,
        ["issue=2026100108"],
        data,
        manifest,
        unit={"date": "2026-10-01", "part": "08"},
        required_files=["issue=2026100108/manifest.json"],
    )

    with tarfile.open(data, "r:xz") as tar:
        assert tar.extractfile(member).read() == content
