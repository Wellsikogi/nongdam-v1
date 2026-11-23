"""검증이 끝난 경매 Bronze 파티션을 시장 단위 JSON으로 묶는다.

API 호출은 시장·수집분류별로 분리하지만 HDFS에는 작은 파일을 그대로 올리지 않는다.
각 출력 JSON은 동일 시장의 원본 payload 객체를 배열로 보존하므로 Spark의
``multiLine=true`` JSON reader로 기존 Silver 변환 로직을 그대로 사용할 수 있다.
"""

import argparse
import hashlib
import json
from pathlib import Path

from mvp_pipeline.common import clean, configure_utf8_stdio, write_json
from mvp_pipeline.reference_data import (
    DEFAULT_AUCTION_COLLECTION_SCOPE,
    DEFAULT_AUCTION_MARKET_MASTER,
    DEFAULT_OPERATIONAL_ITEM_SCOPE,
    load_auction_collection_scope,
    load_auction_market_master,
)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument(
        "--market-config",
        type=Path,
        default=DEFAULT_AUCTION_MARKET_MASTER,
    )
    parser.add_argument(
        "--collection-config",
        type=Path,
        default=DEFAULT_AUCTION_COLLECTION_SCOPE,
    )
    parser.add_argument(
        "--operational-item-config",
        type=Path,
        default=DEFAULT_OPERATIONAL_ITEM_SCOPE,
    )
    return parser.parse_args()


def sha256_file(path, chunk_size=1024 * 1024):
    digest = hashlib.sha256()
    with Path(path).open("rb") as file:
        while chunk := file.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def partition_index(source):
    source = Path(source)
    if not source.is_dir():
        raise RuntimeError(f"경매 Bronze 파티션 경로가 없습니다: {source}")

    index = {}
    for path in sorted(source.glob("market=*/item=*.json")):
        market_code = path.parent.name.removeprefix("market=")
        collection_code = path.stem.removeprefix("item=")
        key = (market_code, collection_code)
        if key in index:
            raise RuntimeError(f"중복 경매 Bronze 파티션입니다: {key}")
        index[key] = path
    return index


def validate_partition(payload, path, market_code, collection_code):
    if not isinstance(payload, dict):
        raise RuntimeError(f"경매 Bronze payload가 객체가 아닙니다: {path}")

    metadata = payload.get("metadata")
    rows = payload.get("rows")
    if not isinstance(metadata, dict) or not isinstance(rows, list):
        raise RuntimeError(f"경매 Bronze metadata/rows 형식이 잘못됐습니다: {path}")

    payload_market = clean(metadata.get("market_code"))
    payload_collection = clean(
        metadata.get("collection_code", metadata.get("item_code"))
    )
    if payload_market != market_code:
        raise RuntimeError(
            "경매 Bronze 시장코드가 경로와 다릅니다: "
            f"path={market_code}, payload={payload_market}, file={path}"
        )
    if payload_collection != collection_code:
        raise RuntimeError(
            "경매 Bronze 수집분류가 경로와 다릅니다: "
            f"path={collection_code}, payload={payload_collection}, file={path}"
        )

    try:
        total_count = int(metadata.get("total_count", 0))
    except (TypeError, ValueError) as error:
        raise RuntimeError(
            f"경매 Bronze total_count가 정수가 아닙니다: {path}"
        ) from error
    if total_count != len(rows):
        raise RuntimeError(
            "경매 Bronze total_count와 rows 수가 다릅니다: "
            f"expected={total_count}, actual={len(rows)}, file={path}"
        )
    return len(rows)


def audit_auction_bronze_partitions(
    source,
    *,
    expected_market_codes,
    expected_collection_codes,
):
    """원본 시장×수집분류 파일을 변경하지 않고 구조·행 수·해시를 검증한다."""
    source = Path(source)
    expected_market_codes = tuple(sorted(expected_market_codes))
    expected_collection_codes = tuple(sorted(expected_collection_codes))
    expected_keys = {
        (market_code, collection_code)
        for market_code in expected_market_codes
        for collection_code in expected_collection_codes
    }
    actual = partition_index(source)
    actual_keys = set(actual)
    missing = sorted(expected_keys - actual_keys)
    unexpected = sorted(actual_keys - expected_keys)
    if missing or unexpected:
        raise RuntimeError(
            "경매 Bronze 파티션 구성이 기준과 다릅니다: "
            f"missing={missing[:10]}, unexpected={unexpected[:10]}, "
            f"missing_count={len(missing)}, unexpected_count={len(unexpected)}"
        )

    source_records = []
    market_row_counts = {market_code: 0 for market_code in expected_market_codes}
    total_rows = 0
    for market_code in expected_market_codes:
        for collection_code in expected_collection_codes:
            path = actual[(market_code, collection_code)]
            payload = json.loads(path.read_text(encoding="utf-8"))
            row_count = validate_partition(
                payload,
                path,
                market_code,
                collection_code,
            )
            source_records.append(
                {
                    "market_code": market_code,
                    "collection_code": collection_code,
                    "source_path": str(path),
                    "size_bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                    "row_count": row_count,
                }
            )
            market_row_counts[market_code] += row_count
            total_rows += row_count

    return {
        "status": "PASS",
        "schema_version": "auction_bronze_partition_audit_v1",
        "source": str(source),
        "layout": "MARKET_COLLECTION_FILES",
        "market_count": len(expected_market_codes),
        "collection_count": len(expected_collection_codes),
        "source_file_count": len(source_records),
        "row_count": total_rows,
        "source_total_bytes": sum(row["size_bytes"] for row in source_records),
        "market_row_counts": market_row_counts,
        "source_files": source_records,
    }


def write_market_bundle(output_path, payloads):
    """큰 배열 전체를 메모리에 쌓지 않고 원자적으로 JSON 배열을 작성한다."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
    with temporary_path.open("w", encoding="utf-8", newline="\n") as file:
        file.write("[\n")
        for index, payload in enumerate(payloads):
            if index:
                file.write(",\n")
            json.dump(payload, file, ensure_ascii=False, separators=(",", ":"))
        file.write("\n]\n")
    temporary_path.replace(output_path)


def bundle_auction_bronze(
    source,
    output,
    *,
    expected_market_codes,
    expected_collection_codes,
):
    source = Path(source)
    output = Path(output)
    expected_market_codes = tuple(sorted(expected_market_codes))
    expected_collection_codes = tuple(sorted(expected_collection_codes))
    expected_keys = {
        (market_code, collection_code)
        for market_code in expected_market_codes
        for collection_code in expected_collection_codes
    }
    actual = partition_index(source)
    actual_keys = set(actual)
    missing = sorted(expected_keys - actual_keys)
    unexpected = sorted(actual_keys - expected_keys)
    if missing or unexpected:
        raise RuntimeError(
            "경매 Bronze 파티션 구성이 기준과 다릅니다: "
            f"missing={missing[:10]}, unexpected={unexpected[:10]}, "
            f"missing_count={len(missing)}, unexpected_count={len(unexpected)}"
        )

    source_records = []
    market_reports = []
    total_rows = 0
    for market_code in expected_market_codes:
        payloads = []
        market_rows = 0
        for collection_code in expected_collection_codes:
            path = actual[(market_code, collection_code)]
            payload = json.loads(path.read_text(encoding="utf-8"))
            row_count = validate_partition(
                payload,
                path,
                market_code,
                collection_code,
            )
            payloads.append(payload)
            market_rows += row_count
            source_records.append(
                {
                    "market_code": market_code,
                    "collection_code": collection_code,
                    "source_path": str(path),
                    "size_bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                    "row_count": row_count,
                }
            )

        bundle_path = output / f"market={market_code}" / "auction.json"
        write_market_bundle(bundle_path, payloads)
        market_reports.append(
            {
                "market_code": market_code,
                "source_file_count": len(payloads),
                "row_count": market_rows,
                "bundle_path": str(bundle_path),
                "bundle_size_bytes": bundle_path.stat().st_size,
                "bundle_sha256": sha256_file(bundle_path),
            }
        )
        total_rows += market_rows

    source_file_count = len(source_records)
    bundle_file_count = len(market_reports)
    return {
        "status": "PASS",
        "schema_version": "auction_bronze_bundle_v1",
        "source": str(source),
        "output": str(output),
        "market_count": len(expected_market_codes),
        "collection_count": len(expected_collection_codes),
        "source_file_count": source_file_count,
        "bundle_file_count": bundle_file_count,
        "file_count_reduction": source_file_count - bundle_file_count,
        "file_count_reduction_ratio": (
            1 - bundle_file_count / source_file_count if source_file_count else 0
        ),
        "row_count": total_rows,
        "source_total_bytes": sum(row["size_bytes"] for row in source_records),
        "bundle_total_bytes": sum(row["bundle_size_bytes"] for row in market_reports),
        "source_files": source_records,
        "bundles": market_reports,
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    markets = load_auction_market_master(args.market_config)
    collections = load_auction_collection_scope(
        args.collection_config,
        item_scope_path=args.operational_item_config,
    )
    report = bundle_auction_bronze(
        args.source,
        args.output,
        expected_market_codes=[row["market_code"] for row in markets],
        expected_collection_codes=[row["collection_code"] for row in collections],
    )
    write_json(args.report, report)
    print("source files:", report["source_file_count"])
    print("bundled files:", report["bundle_file_count"])
    print("rows:", report["row_count"])
    print("file reduction:", f"{report['file_count_reduction_ratio']:.2%}")
    print("report:", args.report.resolve())
    print("PASS: 경매 Bronze를 시장 단위 파일로 묶었습니다.")


if __name__ == "__main__":
    main()
