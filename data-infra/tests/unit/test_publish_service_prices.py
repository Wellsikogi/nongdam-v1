"""데이터 서버 → 백엔드 가격 발행기 검증.

이 경로가 없어서 운영 화면의 36개 품목 중 31개가 0원으로 나왔다. 이제 생겼으니
"무엇을 보내고 무엇을 거부하는가"를 촘촘히 못 박아 둔다. 특히 단위(1kg)와
지역명(전국)은 백엔드 계약·데이터 의미와 직결되므로 값까지 확인한다.
"""

import pytest

from mvp_pipeline.publish_service_prices import (
    SERVICE_UNIT,
    load_unconvertible_items,
    normalize_rows,
    resolve_columns,
    resolve_partitions,
)
from mvp_pipeline.service_api import load_product_mapping

MAPPING = (
    {"CABBAGE": "cabbage", "RADISH": "radish", "AEHOBAK": "pumpkin"},
    {"배추": "cabbage", "무": "radish", "애호박": "pumpkin"},
)

FIELDS = [
    "date",
    "item_code",
    "retail_price_mean",
    "wholesale_price_mean",
    "retail_price_status",
    "wholesale_price_status",
    "price_gold_version",
]


def rows(*records):
    return [dict(zip(FIELDS, record, strict=True)) for record in records]


def normalize(record, *, markets=("retail",), region_name="전국", unconvertible=()):
    """레코드 한 줄을 발행기에 태운다. (items, rejected, excluded) 를 돌려준다."""
    return normalize_rows(
        rows(record),
        resolve_columns(FIELDS),
        MAPPING,
        markets=list(markets),
        region_name=region_name,
        default_source="price-gold",
        unconvertible=unconvertible,
    )


# ----------------------------------------------------------------------
# 컬럼 해석
# ----------------------------------------------------------------------
def test_운영_Gold_헤더를_그대로_읽는다():
    # 운영 price_daily_2026-09-18.csv 의 실제 헤더 순서
    header = [
        "date",
        "item_code",
        "retail_price_mean",
        "wholesale_price_mean",
        "retail_valid_city_count",
        "retail_price_status",
        "wholesale_price_status",
        "price_gold_version",
    ]
    columns = resolve_columns(header)

    assert columns["date"] == "date"
    assert columns["retail_price"] == "retail_price_mean"
    assert columns["wholesale_price"] == "wholesale_price_mean"
    assert columns["source_name"] == "price_gold_version"


def test_날짜_컬럼이_없으면_거부한다():
    with pytest.raises(RuntimeError, match="date"):
        resolve_columns(["item_code", "retail_price_mean"])


def test_가격_컬럼이_하나도_없으면_거부한다():
    with pytest.raises(RuntimeError, match="retail_price_mean"):
        resolve_columns(["date", "item_code"])


# ----------------------------------------------------------------------
# 정상 변환
# ----------------------------------------------------------------------
def test_소매가를_백엔드_계약대로_바꾼다():
    items, rejected, _ = normalize(
        ["2026-09-18", "CABBAGE", "5096.96823219129", "15316.9", "COMPLETE", "COMPLETE", "mvp_price_daily_v5"]
    )

    assert rejected == []
    assert items == [
        {
            "productCode": "cabbage",
            "marketType": "RETAIL",
            "regionName": "전국",
            "priceDate": "2026-09-18",
            "price": 5096.97,
            "unit": "1kg",
            "grade": None,
            "sourceName": "mvp_price_daily_v5",
        }
    ]


def test_단위는_언제나_1kg다():
    # 백엔드가 unit 1kg 이 아니면 400 으로 거부한다.
    items, _, _ = normalize(
        ["2026-09-18", "RADISH", "1200", "800", "COMPLETE", "COMPLETE", "v5"]
    )

    assert {item["unit"] for item in items} == {SERVICE_UNIT}


def test_기본은_소매만_보낸다():
    items, _, _ = normalize(
        ["2026-09-18", "CABBAGE", "5000", "15000", "COMPLETE", "COMPLETE", "v5"]
    )

    assert [item["marketType"] for item in items] == ["RETAIL"]


def test_both이면_한_행에서_두_건이_나온다():
    items, _, _ = normalize(
        ["2026-09-18", "CABBAGE", "5000", "15000", "COMPLETE", "COMPLETE", "v5"],
        markets=("retail", "wholesale"),
    )

    assert [item["marketType"] for item in items] == ["RETAIL", "WHOLESALE"]
    assert [item["price"] for item in items] == [5000.0, 15000.0]


def test_품목코드를_백엔드_product_code로_바꾼다():
    # AEHOBAK(애호박)은 product_code 가 pumpkin 이라 헷갈리기 쉽다.
    items, _, _ = normalize(
        ["2026-09-18", "AEHOBAK", "2214.62", "", "COMPLETE", "", "v5"]
    )

    assert items[0]["productCode"] == "pumpkin"


def test_Gold_버전이_출처로_들어간다():
    items, _, _ = normalize(
        ["2026-09-18", "CABBAGE", "5000", "", "COMPLETE", "", "mvp_price_daily_v5"]
    )

    assert items[0]["sourceName"] == "mvp_price_daily_v5"


# ----------------------------------------------------------------------
# 거부
# ----------------------------------------------------------------------
def test_상태가_COMPLETE가_아니면_보내지_않는다():
    # 비제철이라 조사 도시가 모자란 값. 화면에 올리면 안 된다.
    items, rejected, _ = normalize(
        ["2026-09-18", "CABBAGE", "5000", "", "INSUFFICIENT_CITIES", "", "v5"]
    )

    assert items == []
    assert "INSUFFICIENT_CITIES" in rejected[0]["reason"]


def test_가격이_비면_불량이_아니라_그냥_건너뛴다():
    # 그날 그 시장 가격이 없는 것은 흔한 일이다.
    items, rejected, _ = normalize(
        ["2026-09-18", "CABBAGE", "", "", "COMPLETE", "COMPLETE", "v5"],
        markets=("retail", "wholesale"),
    )

    assert items == []
    assert rejected == []


def test_0원_이하는_거부한다():
    items, rejected, _ = normalize(
        ["2026-09-18", "CABBAGE", "0", "", "COMPLETE", "", "v5"]
    )

    assert items == []
    assert "0 이하" in rejected[0]["reason"]


def test_숫자가_아닌_가격은_거부한다():
    items, rejected, _ = normalize(
        ["2026-09-18", "CABBAGE", "없음", "", "COMPLETE", "", "v5"]
    )

    assert items == []
    assert "숫자" in rejected[0]["reason"]


def test_기준표에_없는_품목은_거부한다():
    items, rejected, _ = normalize(
        ["2026-09-18", "UNKNOWN_ITEM", "5000", "", "COMPLETE", "", "v5"]
    )

    assert items == []
    assert "기준표에 없는 품목" in rejected[0]["reason"]


def test_날짜를_못_읽으면_거부한다():
    items, rejected, _ = normalize(
        ["날짜아님", "CABBAGE", "5000", "", "COMPLETE", "", "v5"]
    )

    assert items == []
    assert "날짜" in rejected[0]["reason"]


def test_YYYYMMDD_날짜도_읽는다():
    items, _, _ = normalize(
        ["20260918", "CABBAGE", "5000", "", "COMPLETE", "", "v5"]
    )

    assert items[0]["priceDate"] == "2026-09-18"


# ----------------------------------------------------------------------
# 1kg 환산이 안 된 품목
#
# KAMIS 환산가격은 g 단위만 kg 로 바꿔 준다. `개`·`포기` 는 원본 가격이 그대로
# 남아서 사과가 22,936원/kg(실제로는 10개들이 상자 값)처럼 몇 배로 보인다.
# 가격 계약이 "환산 불가 데이터는 적재하지 않는다"고 했으므로 여기서 막는다.
# ----------------------------------------------------------------------
def test_환산_안_된_품목은_보내지_않는다():
    items, rejected, excluded = normalize(
        ["2026-09-18", "CABBAGE", "5212", "", "COMPLETE", "", "v5"],
        unconvertible={("CABBAGE", "retail")},
    )

    assert items == []
    # 데이터가 틀린 게 아니라 아직 환산이 안 된 것이라 불량으로 세지 않는다.
    assert rejected == []
    assert excluded == [{"item_code": "CABBAGE", "market": "RETAIL"}]


def test_환산_제외는_시장별로_따로_본다():
    # 배추는 소매만 환산이 안 됐다. 도매까지 같이 막으면 안 된다.
    items, _, excluded = normalize(
        ["2026-09-18", "CABBAGE", "5212", "15317", "COMPLETE", "COMPLETE", "v5"],
        markets=("retail", "wholesale"),
        unconvertible={("CABBAGE", "retail")},
    )

    assert [item["marketType"] for item in items] == ["WHOLESALE"]
    assert [entry["market"] for entry in excluded] == ["RETAIL"]


def test_제외표가_비면_전부_보낸다():
    items, _, excluded = normalize(
        ["2026-09-18", "CABBAGE", "5212", "", "COMPLETE", "", "v5"],
        unconvertible=set(),
    )

    assert len(items) == 1
    assert excluded == []


def test_커밋된_제외표를_읽는다():
    blocked = load_unconvertible_items("config/price_unit_unconvertible_items.csv")

    # 개·포기 단위 12품목은 kg 환산 정책이 적용되므로 더는 차단하지 않는다.
    assert blocked == set()


def test_제외표가_없으면_아무것도_막지_않는다(tmp_path):
    assert load_unconvertible_items(tmp_path / "없는파일.csv") == set()


def test_제외표의_알_수_없는_시장은_무시한다(tmp_path):
    path = tmp_path / "blocked.csv"
    path.write_text(
        "item_code,market,source_unit,note\n"
        "CABBAGE,retail,포기,\n"
        "CABBAGE,auction,개,오타\n",
        encoding="utf-8",
    )

    assert load_unconvertible_items(path) == {("CABBAGE", "retail")}


# ----------------------------------------------------------------------
# 파티션 선택
# ----------------------------------------------------------------------
class FakeHdfs:
    def __init__(self, dates):
        self.dates = list(dates)

    def list_status(self, path):
        return [{"pathSuffix": f"date={d}", "type": "DIRECTORY"} for d in self.dates]


def test_없는_날짜는_건너뛰고_있는_것만_읽는다():
    from datetime import date as d

    client = FakeHdfs(["2026-09-17", "2026-09-18"])
    paths, found, missing = resolve_partitions(
        client,
        "/nongdam/prod",
        dates=[d(2026, 9, 17), d(2026, 9, 19)],
        date_from=None,
        date_to=None,
    )

    assert found == ["2026-09-17"]
    assert missing == ["2026-09-19"]
    assert paths == ["/nongdam/prod/gold/price_daily/date=2026-09-17"]


def test_기간을_주면_그_사이_파티션만_고른다():
    from datetime import date as d

    client = FakeHdfs(["2026-09-14", "2026-09-17", "2026-09-18", "2026-09-21"])
    _, found, _ = resolve_partitions(
        client,
        "/nongdam/prod",
        dates=[],
        date_from=d(2026, 9, 17),
        date_to=d(2026, 9, 18),
    )

    assert found == ["2026-09-17", "2026-09-18"]


def test_아무것도_안_주면_전체_파티션을_고른다():
    client = FakeHdfs(["2026-09-18", "2026-09-14"])
    _, found, missing = resolve_partitions(
        client, "/nongdam/prod", dates=[], date_from=None, date_to=None
    )

    assert found == ["2026-09-14", "2026-09-18"]
    assert missing == []


# ----------------------------------------------------------------------
# 실제 기준표
# ----------------------------------------------------------------------
def test_커밋된_기준표로도_전_품목이_변환된다():
    mapping = load_product_mapping("config/service_product_mapping.csv")
    by_code = mapping[0]
    records = [
        ["2026-09-18", code, "3000", "", "COMPLETE", "", "v5"] for code in by_code
    ]
    items, rejected, _ = normalize_rows(
        rows(*records),
        resolve_columns(FIELDS),
        mapping,
        markets=["retail"],
        region_name="전국",
        default_source="price-gold",
    )

    assert rejected == []
    assert len(items) == len(by_code) == 36
    assert {item["regionName"] for item in items} == {"전국"}


# ----------------------------------------------------------------------
# 배치 응답 읽기
#
# 두 내부 API 가 같은 뜻을 다른 이름으로 돌려준다. 예측은 inserted,
# 가격은 insertedCount 다. 한쪽만 읽으면 적재가 끝났는데 리포트에 0 이 찍힌다.
# ----------------------------------------------------------------------
def test_가격_API의_Count_접미사_응답을_읽는다():
    from mvp_pipeline.service_api import count_from

    result = {"insertedCount": 22, "updatedCount": 0, "totalCount": 22}

    assert count_from(result, "inserted") == 22
    assert count_from(result, "updated") == 0
    assert count_from(result, "total") == 22


def test_예측_API의_접미사_없는_응답도_읽는다():
    from mvp_pipeline.service_api import count_from

    result = {"inserted": 245, "updated": 5, "total": 250}

    assert count_from(result, "inserted") == 245
    assert count_from(result, "total") == 250


def test_없는_필드는_0으로_본다():
    from mvp_pipeline.service_api import count_from

    assert count_from({}, "inserted") == 0
    assert count_from({"inserted": None}, "inserted") == 0
