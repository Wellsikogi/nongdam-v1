"""HDFS 가격 Gold를 메인 서버 백엔드의 서비스 DB로 넘긴다.

예측(publish_service_predictions)과 짝을 이루는 가격 쪽 통로다. 여태 이 통로가
없어서 백엔드 `product_prices` 에는 손으로 넣은 31행만 있었고, 36개 품목 중
31개가 화면에 0원으로 나왔다.

    POST {api_base_url}/api/v1/internal/products/prices/batch
    헤더: PORTFOLIO_REDACTED_API_KEY_HEADER

백엔드는 (품목·시장·지역·일자·단위·등급)으로 Upsert하므로 같은 날짜를 다시
실행해도 안전하다.

적재 규칙
  * Gold 의 가격은 이미 1kg 기준이다(docs/price/PRICE_DATA_CONTRACT.md).
    백엔드도 unit 이 1kg 이 아니면 400 으로 거부한다.
  * `{시장}_price_status` 가 COMPLETE 인 행만 보낸다. INSUFFICIENT_CITIES 처럼
    조사 표본이 모자란 값은 화면에 올리지 않는다.
  * 지역명은 `전국`. Gold 의 가격은 주산지 생산량으로 가중평균한 전국 대표값이지
    특정 도시 가격이 아니다. 서울로 적재하면 데이터 성격을 속이게 된다.
  * 등급은 비운다. Gold 는 등급을 가로질러 집계한 값이다.
  * 기본은 소매만 보낸다. 도매는 단위 환산이 아직 불안정해(애호박 도매가
    소매의 17배로 나오는 등) 기본에서 뺐다. --market 으로 열 수 있다.
"""

import argparse
import os
from datetime import date, timedelta
from pathlib import PurePosixPath

from mvp_pipeline.common import (
    clean,
    configure_utf8_stdio,
    now_seoul_iso,
    parse_number,
    write_json,
)
from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env
from mvp_pipeline.service_api import (
    load_product_mapping,
    load_unconvertible_items,
    publish_batches,
    read_hdfs_csv,
    read_local_csv,
)

BATCH_ENDPOINT = "/api/v1/internal/products/prices/batch"

# 백엔드가 받는 단위. 이 값 외에는 400 으로 거부된다.
SERVICE_UNIT = "1kg"

# Gold 가 "이 값은 믿어도 된다"고 표시한 상태.
COMPLETE_STATUS = "COMPLETE"

DEFAULT_REGION_NAME = "전국"

# 컬럼명이 바뀔 수 있어 별칭을 허용한다. 필수 컬럼이 안 잡히면 즉시 실패한다.
COLUMN_ALIASES = {
    "date": ("date", "price_date", "기준일"),
    "item_code": ("item_code", "product_item_code"),
    "item_name": ("item_name", "품목명"),
    "retail_price": ("retail_price_mean", "retail_price", "retail_price_won_per_kg"),
    "wholesale_price": (
        "wholesale_price_mean",
        "wholesale_price",
        "wholesale_price_won_per_kg",
    ),
    "retail_status": ("retail_price_status",),
    "wholesale_status": ("wholesale_price_status",),
    "source_name": ("price_gold_version", "source_name", "source"),
}

MARKETS = {
    "retail": ("RETAIL", "retail_price", "retail_status"),
    "wholesale": ("WHOLESALE", "wholesale_price", "wholesale_status"),
}


# ----------------------------------------------------------------------
# 컬럼 해석
# ----------------------------------------------------------------------
def resolve_columns(fieldnames):
    available = {clean(name): name for name in (fieldnames or []) if clean(name)}
    resolved = {}
    for canonical, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in available:
                resolved[canonical] = available[alias]
                break

    if "date" not in resolved:
        raise RuntimeError("가격 Gold CSV에 date 컬럼이 없습니다.")
    if "item_code" not in resolved and "item_name" not in resolved:
        raise RuntimeError("가격 Gold CSV에 item_code 또는 item_name 컬럼이 필요합니다.")
    if "retail_price" not in resolved and "wholesale_price" not in resolved:
        raise RuntimeError(
            "가격 Gold CSV에 retail_price_mean 또는 wholesale_price_mean 컬럼이 없습니다."
        )
    return resolved


def parse_iso_date(value):
    text = clean(value)
    if not text:
        return None
    if len(text) == 8 and text.isdigit():
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def cell(row, columns, key):
    column = columns.get(key)
    return row.get(column) if column else None


def normalize_rows(
    rows, columns, mapping, *, markets, region_name, default_source, unconvertible=()
):
    """Gold 행을 백엔드 계약에 맞는 항목으로 바꾼다.

    한 행에서 소매·도매 두 건이 나올 수 있어 입력 행 수와 출력 건수는 다르다.

    반환은 (보낼 항목, 불량 행, 단위 때문에 뺀 항목) 세 가지다. 단위 제외는
    데이터가 틀린 게 아니라 아직 환산이 안 된 것이므로 불량과 섞지 않는다.
    """
    by_code, by_name = mapping
    blocked = set(unconvertible)
    items, rejected, excluded = [], [], []

    for index, row in enumerate(rows, start=2):  # 헤더가 1행
        raw_date = cell(row, columns, "date")
        price_date = parse_iso_date(raw_date)
        if price_date is None:
            rejected.append(
                {"row": index, "reason": f"날짜를 읽을 수 없습니다: {raw_date!r}"}
            )
            continue

        item_code = clean(cell(row, columns, "item_code"))
        item_name = clean(cell(row, columns, "item_name"))
        product_code = by_code.get(item_code) or by_name.get(item_name)
        if not product_code:
            rejected.append(
                {
                    "row": index,
                    "reason": (
                        f"기준표에 없는 품목입니다: "
                        f"item_code={item_code!r} item_name={item_name!r}"
                    ),
                }
            )
            continue

        source_name = clean(cell(row, columns, "source_name")) or default_source

        for market in markets:
            market_type, price_key, status_key = MARKETS[market]
            raw_price = cell(row, columns, price_key)
            if clean(raw_price) == "":
                # 그날 그 시장 가격이 없는 것은 흔한 일이라 불량으로 세지 않는다.
                continue

            if (item_code, market) in blocked:
                # 1kg 환산이 안 된 품목. 그대로 보내면 화면에 몇 배 부풀려 나간다.
                excluded.append({"item_code": item_code, "market": market_type})
                continue

            status = clean(cell(row, columns, status_key))
            if status and status != COMPLETE_STATUS:
                rejected.append(
                    {
                        "row": index,
                        "reason": f"{product_code} {market_type} 상태가 {status}라 보내지 않습니다.",
                    }
                )
                continue

            price = parse_number(raw_price)
            if price is None:
                rejected.append(
                    {
                        "row": index,
                        "reason": (
                            f"{product_code} {market_type} 가격을 숫자로 "
                            f"읽을 수 없습니다: {raw_price!r}"
                        ),
                    }
                )
                continue
            if price <= 0:
                rejected.append(
                    {
                        "row": index,
                        "reason": f"{product_code} {market_type} 가격이 0 이하입니다: {price}",
                    }
                )
                continue

            items.append(
                {
                    "productCode": product_code,
                    "marketType": market_type,
                    "regionName": region_name,
                    "priceDate": price_date.isoformat(),
                    # Gold 는 소수점을 길게 들고 있다. 원 단위 아래는 의미가 없다.
                    "price": round(float(price), 2),
                    "unit": SERVICE_UNIT,
                    "grade": None,
                    "sourceName": source_name,
                }
            )

    return items, rejected, excluded


# ----------------------------------------------------------------------
# 입력 경로
# ----------------------------------------------------------------------
def daterange(start, end):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def resolve_partitions(client, hdfs_root, *, dates, date_from, date_to):
    """읽을 date= 파티션 경로를 정한다. 없는 날짜는 건너뛴다."""
    base = f"{hdfs_root.rstrip('/')}/gold/price_daily"
    listing = client.list_status(base)
    available = {
        entry["pathSuffix"][len("date=") :]
        for entry in listing
        if entry.get("pathSuffix", "").startswith("date=")
    }

    if dates:
        wanted = [d.isoformat() for d in dates]
    elif date_from and date_to:
        wanted = [d.isoformat() for d in daterange(date_from, date_to)]
    else:
        wanted = sorted(available)

    found = [d for d in wanted if d in available]
    missing = [d for d in wanted if d not in available]
    return [f"{base}/date={d}" for d in found], found, missing


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
def build_parser():
    parser = argparse.ArgumentParser(description="HDFS 가격 Gold를 백엔드 서비스 DB로 발행한다.")
    source = parser.add_argument_group("입력")
    source.add_argument("--hdfs-root", default=os.getenv("HDFS_ROOT", "/nongdam/prod"))
    source.add_argument(
        "--date",
        action="append",
        dest="dates",
        default=[],
        help="적재할 날짜(YYYY-MM-DD). 여러 번 줄 수 있다.",
    )
    source.add_argument("--from", dest="date_from", help="시작일(YYYY-MM-DD). 백필용.")
    source.add_argument("--to", dest="date_to", help="종료일(YYYY-MM-DD). 백필용.")
    source.add_argument("--local-root", help="HDFS 대신 읽을 로컬 CSV 경로.")
    source.add_argument(
        "--allow-missing-marker",
        action="store_true",
        help="완료 표시 없이도 읽는다. Smoke 전용.",
    )

    shape = parser.add_argument_group("적재 형태")
    shape.add_argument(
        "--market",
        choices=["retail", "wholesale", "both"],
        default="retail",
        help="보낼 시장. 기본 retail (도매는 단위 환산 검증 전).",
    )
    shape.add_argument("--region-name", default=DEFAULT_REGION_NAME)
    shape.add_argument("--source-name", default="price-gold", help="Gold 버전이 없을 때 쓸 출처명.")
    shape.add_argument(
        "--unconvertible-items",
        default="config/price_unit_unconvertible_items.csv",
        help="1kg 환산이 안 돼 적재에서 빼는 (품목,시장) 표.",
    )
    shape.add_argument(
        "--allow-unconvertible",
        action="store_true",
        help="환산 안 된 품목도 그대로 보낸다. 화면에 몇 배 부풀려 나가므로 검증용으로만.",
    )

    target = parser.add_argument_group("전송")
    target.add_argument("--api-base-url", default=os.getenv("NONGDAM_API_BASE_URL", ""))
    target.add_argument("--api-key-env", default="PORTFOLIO_REDACTED_API_KEY_ENV")
    target.add_argument("--mapping", default="config/service_product_mapping.csv")
    target.add_argument("--batch-size", type=int, default=500)
    target.add_argument("--timeout", type=float, default=30.0)
    target.add_argument("--max-attempts", type=int, default=3)
    target.add_argument("--backoff-seconds", type=float, default=2.0)
    target.add_argument("--max-rejected-ratio", type=float, default=0.2)
    target.add_argument("--dry-run", action="store_true")
    target.add_argument("--status-report")
    return parser


def main(argv=None):
    configure_utf8_stdio()
    args = build_parser().parse_args(argv)

    markets = ["retail", "wholesale"] if args.market == "both" else [args.market]
    mapping = load_product_mapping(args.mapping)

    parsed_dates = []
    for value in args.dates:
        parsed = parse_iso_date(value)
        if parsed is None:
            raise SystemExit(f"--date 형식이 잘못됐습니다: {value}")
        parsed_dates.append(parsed)
    date_from = parse_iso_date(args.date_from) if args.date_from else None
    date_to = parse_iso_date(args.date_to) if args.date_to else None
    if bool(args.date_from) != bool(args.date_to):
        raise SystemExit("--from 과 --to 는 함께 지정해야 합니다.")
    if date_from and date_to and date_from > date_to:
        raise SystemExit("--from 이 --to 보다 늦습니다.")

    rows, fieldnames = [], None
    missing = []
    if args.local_root:
        rows, fieldnames = read_local_csv(args.local_root, kind="가격 Gold CSV")
        sources = [str(args.local_root)]
    else:
        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        sources, found, missing = resolve_partitions(
            client,
            args.hdfs_root,
            dates=parsed_dates,
            date_from=date_from,
            date_to=date_to,
        )
        if not sources:
            raise SystemExit(
                f"읽을 파티션이 없습니다. 요청 {len(missing)}일이 모두 비어 있습니다: "
                f"{', '.join(missing[:10])}"
            )
        for path in sources:
            part_rows, part_fields = read_hdfs_csv(
                client,
                path,
                require_marker=not args.allow_missing_marker,
                kind="가격 Gold CSV",
            )
            if fieldnames is None:
                fieldnames = part_fields
            elif list(part_fields) != list(fieldnames):
                raise SystemExit(
                    f"파티션 간 헤더가 다릅니다: {PurePosixPath(path).name}"
                )
            rows.extend(part_rows)

    unconvertible = (
        set() if args.allow_unconvertible else load_unconvertible_items(args.unconvertible_items)
    )
    columns = resolve_columns(fieldnames)
    items, rejected, excluded = normalize_rows(
        rows,
        columns,
        mapping,
        markets=markets,
        region_name=args.region_name,
        default_source=args.source_name,
        unconvertible=unconvertible,
    )

    print(
        f"파티션 {len(sources)}개 / 원본 {len(rows)}행 → 유효 {len(items)}건, "
        f"불량 {len(rejected)}건, 단위미환산 제외 {len(excluded)}건 "
        f"(시장 {'+'.join(markets)}, 지역 {args.region_name})"
    )
    if excluded:
        codes = sorted({entry["item_code"] for entry in excluded})
        print(f"  1kg 환산 안 돼 뺀 품목 {len(codes)}종: {', '.join(codes)}")
    if missing:
        print(f"  파티션 없어 건너뜀 {len(missing)}일: {', '.join(missing[:10])}")
    for entry in rejected[:10]:
        print(f"  제외 {entry['row']}행: {entry['reason']}")
    if len(rejected) > 10:
        print(f"  ... 외 {len(rejected) - 10}건은 상태보고서를 확인하세요.")

    report = {
        "generated_at": now_seoul_iso(),
        "sources": sources,
        "missing_dates": missing,
        "markets": markets,
        "region_name": args.region_name,
        "rows_read": len(rows),
        "rows_valid": len(items),
        "rows_rejected": len(rejected),
        "rejected": rejected,
        "rows_excluded_unit": len(excluded),
        "excluded_unit_item_codes": sorted({entry["item_code"] for entry in excluded}),
        "dry_run": bool(args.dry_run),
        "inserted": 0,
        "updated": 0,
        "total": 0,
        "batches": 0,
    }

    def finish(status, message=None):
        report["status"] = status
        if message:
            report["message"] = message
        if args.status_report:
            write_json(args.status_report, report)
        return report

    # 제외 비율은 "보낼 수 있었던 후보" 기준으로 본다. 소매만 보낼 때 도매 컬럼이
    # 비어 있는 것은 제외로 세지 않으므로 분모는 원본 행 수로 충분하다.
    rejected_ratio = len(rejected) / len(rows) if rows else 0.0
    if rejected_ratio > args.max_rejected_ratio:
        finish(
            "failed",
            f"불량 행 비율 {rejected_ratio:.1%}가 허용치 {args.max_rejected_ratio:.1%}를 넘습니다.",
        )
        raise SystemExit(
            f"불량 행이 너무 많습니다: {len(rejected)}/{len(rows)}. 상태보고서: {args.status_report}"
        )
    if not items:
        finish("failed", "전송할 가격이 없습니다.")
        raise SystemExit("전송할 가격이 없습니다.")

    if args.dry_run:
        print("--dry-run이므로 전송하지 않습니다.")
        finish("dry_run")
        return report

    if not args.api_base_url:
        raise SystemExit("--api-base-url 또는 NONGDAM_API_BASE_URL이 필요합니다.")
    api_key = os.getenv(args.api_key_env, "").strip()
    if not api_key:
        raise SystemExit(
            f"{args.api_key_env} 환경변수가 비어 있습니다. "
            "메인 서버의 INTERNAL_API_KEY와 같은 값을 데이터 서버에 설정하세요."
        )

    totals = publish_batches(
        items,
        api_base_url=args.api_base_url,
        endpoint=BATCH_ENDPOINT,
        api_key=api_key,
        batch_size=args.batch_size,
        timeout=args.timeout,
        max_attempts=args.max_attempts,
        backoff_seconds=args.backoff_seconds,
    )
    report.update(totals)
    finish("succeeded")
    print(
        f"적재 완료: 신규 {totals['inserted']} / 갱신 {totals['updated']} "
        f"/ 합계 {totals['total']} ({totals['batches']}배치)"
    )
    return report


if __name__ == "__main__":
    main()
