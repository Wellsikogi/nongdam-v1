"""기간별 가격 Bronze에서 품목별 소매·중도매 제공 범위를 점검한다."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

TARGET_RETAIL_CITY_CODES = {"1101", "2100", "2200", "2401", "2501"}
TARGET_WHOLESALE_MARKET_CODES = {
    "0110211",
    "0210042",
    "0220021",
    "0240123",
    "0250113",
}
IMPORT_MARKERS = ("수입", "중국", "인도", "미국", "호주", "뉴질랜드")
CANDIDATE_NAMES = (
    "콩",
    "참깨",
    "팥",
    "땅콩",
    "녹두",
    "깐마늘(국산)",
    "고구마",
    "들깨",
    "새송이버섯",
    "배추",
    "메밀",
    "생강",
    "방울토마토",
    "미나리",
    "감자",
    "수박",
    "사과",
    "깻잎",
    "양파",
    "브로콜리",
    "느타리버섯",
    "배",
    "멜론",
    "팽이버섯",
    "파프리카",
    "알배기배추",
    "얼갈이배추",
    "오이",
    "호박",
    "시금치",
    "파",
    "양배추",
    "피망",
    "토마토",
    "무",
    "상추",
    "당근",
)


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-root",
        type=Path,
        default=Path("data/mvp/bronze/prices"),
    )
    parser.add_argument(
        "--candidate-summary",
        action="store_true",
        help="확장 후보 37개만 상품·대상 지역·국산 기준으로 요약",
    )
    parser.add_argument(
        "--detail-item",
        action="append",
        default=[],
        help="국산·상품·대상 지역 기준 품종별 행 수와 조사일 수를 출력",
    )
    return parser.parse_args()


def empty_stats():
    return {
        "rows": 0,
        "dates": set(),
        "cities": set(),
        "markets": set(),
        "market_codes": set(),
        "city_codes": set(),
        "grades": set(),
        "varieties": set(),
        "units": set(),
        "categories": set(),
        "eligible_rows": 0,
        "eligible_dates": set(),
        "eligible_locations": set(),
        "eligible_varieties": set(),
        "eligible_variety_rows": Counter(),
        "eligible_variety_dates": defaultdict(set),
    }


def is_domestic_row(row):
    text = " ".join(str(row.get(field) or "") for field in ("item_nm", "vrty_nm"))
    return not any(marker in text for marker in IMPORT_MARKERS)


def is_target_location(row, source):
    if source == "retail":
        return str(row.get("sgg_cd") or "").strip() in TARGET_RETAIL_CITY_CODES
    return str(row.get("mrkt_cd") or "").strip() in TARGET_WHOLESALE_MARKET_CODES


def add_row(stats, row, source):
    name = str(row.get("item_nm") or "").strip()
    if not name:
        return

    item = stats[name]
    item["rows"] += 1
    field_sets = {
        "dates": "exmn_ymd",
        "cities": "sgg_nm",
        "markets": "mrkt_nm",
        "varieties": "vrty_nm",
        "categories": "ctgry_nm",
        "market_codes": "mrkt_cd",
        "city_codes": "sgg_cd",
        "grades": "grd_nm",
    }
    for stat_name, field_name in field_sets.items():
        value = str(row.get(field_name) or "").strip()
        if value:
            item[stat_name].add(value)

    unit = str(row.get("unit") or "").strip()
    unit_size = str(row.get("unit_sz") or "").strip()
    if unit or unit_size:
        item["units"].add(f"{unit_size}{unit}")

    if (
        str(row.get("grd_nm") or "").strip() == "상품"
        and is_domestic_row(row)
        and is_target_location(row, source)
        and row.get("exmn_dd_cnvs_prc") not in (None, "")
    ):
        item["eligible_rows"] += 1
        item["eligible_dates"].add(str(row.get("exmn_ymd") or "").strip())
        location_field = "sgg_nm" if source == "retail" else "mrkt_nm"
        item["eligible_locations"].add(str(row.get(location_field) or "").strip())
        item["eligible_varieties"].add(str(row.get("vrty_nm") or "").strip())
        variety = str(row.get("vrty_nm") or "").strip()
        item["eligible_variety_rows"][variety] += 1
        item["eligible_variety_dates"][variety].add(
            str(row.get("exmn_ymd") or "").strip()
        )


def print_stats(label, stats):
    print(f"\n=== {label} ITEMS ===")
    for name in sorted(stats):
        item = stats[name]
        values = [
            name,
            f"rows={item['rows']}",
            f"dates={len(item['dates'])}",
            f"cities={len(item['cities'])}",
            f"markets={len(item['markets'])}",
            f"varieties={','.join(sorted(item['varieties']))}",
            f"units={','.join(sorted(item['units']))}",
        ]
        print("\t".join(values))


def print_candidate_summary(stats):
    print("\n=== CANDIDATE ELIGIBLE SUMMARY ===")
    print("item\tretail_dates\twholesale_dates\tretail_locations\twholesale_locations")
    for name in CANDIDATE_NAMES:
        retail = stats["retail"][name]
        wholesale = stats["wholesale"][name]
        print(
            "\t".join(
                (
                    name,
                    str(len(retail["eligible_dates"])),
                    str(len(wholesale["eligible_dates"])),
                    str(len(retail["eligible_locations"])),
                    str(len(wholesale["eligible_locations"])),
                )
            )
        )

    print("\n=== ZERO ELIGIBLE DIAGNOSTICS ===")
    for name in CANDIDATE_NAMES:
        for source in ("retail", "wholesale"):
            item = stats[source][name]
            if item["rows"] and not item["eligible_dates"]:
                print(
                    f"{name}/{source}: raw_dates={len(item['dates'])}, "
                    f"grades={sorted(item['grades'])}, "
                    f"location_codes={sorted(item['city_codes'] if source == 'retail' else item['market_codes'])}, "
                    f"varieties={sorted(item['varieties'])}"
                )


def print_item_details(stats, item_names):
    for name in item_names:
        print(f"\n=== ITEM DETAIL: {name} ===")
        for source in ("retail", "wholesale"):
            item = stats[source][name]
            print(source)
            if not item["eligible_variety_rows"]:
                print("  eligible varieties: none")
                continue
            for variety, rows in item["eligible_variety_rows"].most_common():
                dates = len(item["eligible_variety_dates"][variety])
                print(f"  {variety}: rows={rows}, dates={dates}")


def main():
    args = parse_args()
    files = sorted(args.input_root.glob("year=*/month=*/prices.json"))
    if not files:
        raise FileNotFoundError(f"가격 Bronze 파일이 없습니다: {args.input_root}")

    stats = {
        "retail": defaultdict(empty_stats),
        "wholesale": defaultdict(empty_stats),
    }
    for index, path in enumerate(files, start=1):
        with path.open(encoding="utf-8") as handle:
            payload = json.load(handle)
        for row in payload.get("retail_rows", []):
            add_row(stats["retail"], row, "retail")
        for row in payload.get("wholesale_rows", []):
            add_row(stats["wholesale"], row, "wholesale")
        print(
            f"loaded {index}/{len(files)}: {path.parent.parent.name}/{path.parent.name}"
        )

    if args.candidate_summary:
        print_candidate_summary(stats)
    else:
        print_stats("RETAIL", stats["retail"])
        print_stats("WHOLESALE", stats["wholesale"])
    if args.detail_item:
        print_item_details(stats, args.detail_item)


if __name__ == "__main__":
    main()
