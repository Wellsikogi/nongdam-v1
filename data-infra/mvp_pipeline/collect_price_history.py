"""소매·중도매 가격을 월별 Bronze JSON으로 재시작 가능하게 백필한다."""

import argparse
import calendar
import math
import os
from datetime import date, datetime
from pathlib import Path

from mvp_pipeline.collect_prices import (
    PRICE_SOURCES,
    add_sources_argument,
    collect_source,
    create_session,
    normalize_sources,
)
from mvp_pipeline.common import clean, configure_utf8_stdio, now_seoul_iso, write_json

DEFAULT_OUTPUT_ROOT = Path("data/mvp/bronze/prices")


def parse_args():
    parser = argparse.ArgumentParser(
        description="aT 소매·중도매 가격을 월별 Bronze로 백필"
    )
    parser.add_argument("--start-month", required=True, help="시작 월, YYYY-MM")
    parser.add_argument("--end-month", required=True, help="종료 월, YYYY-MM")
    parser.add_argument("--page-size", type=int, default=1000)
    parser.add_argument("--request-interval", type=float, default=0.15)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    add_sources_argument(parser)
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="이미 저장된 월도 다시 수집",
    )
    return parser.parse_args()


def parse_month(value):
    try:
        parsed = datetime.strptime(value, "%Y-%m").date()
    except (TypeError, ValueError) as error:
        raise ValueError(f"잘못된 월 형식입니다: {value!r}, YYYY-MM 필요") from error
    if value != parsed.strftime("%Y-%m"):
        raise ValueError(f"잘못된 월 형식입니다: {value!r}, YYYY-MM 필요")
    return parsed.replace(day=1)


def next_month(value):
    if value.month == 12:
        return date(value.year + 1, 1, 1)
    return date(value.year, value.month + 1, 1)


def iter_months(start_month, end_month):
    if start_month > end_month:
        raise ValueError("start-month는 end-month보다 늦을 수 없습니다.")

    current = start_month
    while current <= end_month:
        yield current
        current = next_month(current)


def month_date_range(month):
    last_day = calendar.monthrange(month.year, month.month)[1]
    return (
        month.replace(day=1).strftime("%Y%m%d"),
        month.replace(day=last_day).strftime("%Y%m%d"),
    )


def validate_rows(rows, start_date, end_date, source):
    mismatches = []
    for index, row in enumerate(rows):
        survey_date = clean(row.get("exmn_ymd"))
        if not start_date <= survey_date <= end_date:
            mismatches.append(
                {
                    "row_index": index,
                    "source": source,
                    "exmn_ymd": survey_date,
                }
            )
        if len(mismatches) >= 10:
            break

    if mismatches:
        raise RuntimeError(f"요청 월과 다른 가격 행이 있습니다: {mismatches}")


def collect_month(
    session,
    service_key,
    month,
    page_size,
    request_interval,
    sources=PRICE_SOURCES,
):
    start_date, end_date = month_date_range(month)
    sources = normalize_sources(sources)
    collected = {f"{source}_rows": [] for source in PRICE_SOURCES}
    request_counts = {source: 0 for source in PRICE_SOURCES}

    for source in sources:
        rows = collect_source(
            session=session,
            source=source,
            service_key=service_key,
            start_date=start_date,
            end_date=end_date,
            page_size=page_size,
            request_interval=request_interval,
        )
        validate_rows(rows, start_date, end_date, source)
        collected[f"{source}_rows"] = rows
        request_counts[source] = max(1, math.ceil(len(rows) / page_size))

    return {
        "metadata": {
            "start_date": start_date,
            "end_date": end_date,
            "collected_at": now_seoul_iso(),
            "timezone": "Asia/Seoul",
            "page_size": page_size,
            "sources": list(sources),
            "retail_count": len(collected["retail_rows"]),
            "wholesale_count": len(collected["wholesale_rows"]),
            "retail_api_request_count": request_counts["retail"],
            "wholesale_api_request_count": request_counts["wholesale"],
        },
        **collected,
    }


def main():
    configure_utf8_stdio()
    args = parse_args()
    start_month = parse_month(args.start_month)
    end_month = parse_month(args.end_month)

    if not 1 <= args.page_size <= 1000:
        raise ValueError("page-size는 1~1000이어야 합니다.")
    if args.request_interval < 0:
        raise ValueError("request-interval은 0 이상이어야 합니다.")

    service_key = os.getenv("PUBLIC_DATA_KEY")
    if not service_key:
        raise RuntimeError(
            "PUBLIC_DATA_KEY가 없습니다. Docker 실행 시 data-infra/.env를 연결하세요."
        )

    months = list(iter_months(start_month, end_month))
    session = create_session()
    saved_months = 0
    skipped_months = 0
    retail_rows = 0
    wholesale_rows = 0
    api_requests = 0

    print("가격 월별 백필")
    print("month range:", args.start_month, "~", args.end_month)
    print("month count:", len(months))

    for index, month in enumerate(months, start=1):
        output_path = (
            args.output_root
            / f"year={month.year:04d}"
            / f"month={month.month:02d}"
            / "prices.json"
        )

        print()
        print(f"MONTH [{index}/{len(months)}]: {month:%Y-%m}")

        if output_path.exists() and not args.overwrite:
            skipped_months += 1
            print("SKIP: 이미 저장된 월입니다.")
            continue

        payload = collect_month(
            session=session,
            service_key=service_key,
            month=month,
            page_size=args.page_size,
            request_interval=args.request_interval,
            sources=args.sources,
        )
        write_json(output_path, payload)

        metadata = payload["metadata"]
        saved_months += 1
        retail_rows += metadata["retail_count"]
        wholesale_rows += metadata["wholesale_count"]
        api_requests += metadata["retail_api_request_count"]
        api_requests += metadata["wholesale_api_request_count"]

        print("retail rows:", metadata["retail_count"])
        print("wholesale rows:", metadata["wholesale_count"])
        print("output:", output_path.resolve())

    print()
    print("=" * 60)
    print("가격 백필 결과")
    print("expected months:", len(months))
    print("saved months:", saved_months)
    print("skipped months:", skipped_months)
    print("saved retail rows:", retail_rows)
    print("saved wholesale rows:", wholesale_rows)
    print("API request count:", api_requests)
    print("output root:", args.output_root.resolve())
    print("PASS: 월별 소매·중도매 가격 백필을 완료했습니다.")


if __name__ == "__main__":
    main()
