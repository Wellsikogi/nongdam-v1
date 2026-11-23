"""데이터 서버 → 백엔드 예측 발행기 검증.

이 경로가 조용히 잘못 동작하면 사용자 화면에 틀린 예측이 올라간다.
그래서 변환 성공보다 "무엇을 거부하는가"를 더 촘촘히 확인한다.
"""

import csv
from datetime import date

import pytest

from mvp_pipeline.publish_service_predictions import (
    derive_signal,
    load_product_mapping,
    merge_csv_documents,
    normalize_rows,
    parse_iso_date,
    post_batch,
    publish,
    read_hdfs_predictions,
    resolve_columns,
)

MAPPING = (
    {"CABBAGE": "cabbage", "RADISH": "radish", "APPLE": "apple"},
    {"배추": "cabbage", "무": "radish", "사과": "apple"},
)


def build_rows(fieldnames, *records):
    return [dict(zip(fieldnames, record)) for record in records], list(fieldnames)


# ----------------------------------------------------------------------
# 기준표
# ----------------------------------------------------------------------
def test_커밋된_기준표가_36종을_양방향으로_매핑한다():
    by_code, by_name = load_product_mapping("config/service_product_mapping.csv")

    assert len(by_code) == 36
    assert len(by_name) == 36
    assert by_code["CABBAGE"] == "cabbage"
    assert by_name["배추"] == "cabbage"
    # 이름이 비슷해 헷갈리는 조합을 콕 집어 확인한다.
    assert by_code["AEHOBAK"] == "pumpkin"
    assert by_code["ZUCCHINI"] == "zucchini"
    assert by_code["GREEN_ONION"] == "greenonion"


def test_product_code가_빈_기준표는_거부한다(tmp_path):
    path = tmp_path / "mapping.csv"
    path.write_text("item_code,item_name,product_code\nCABBAGE,배추,\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="product_code"):
        load_product_mapping(path)


# ----------------------------------------------------------------------
# 컬럼 별칭
# ----------------------------------------------------------------------
def test_catboost_출력_컬럼명을_그대로_인식한다():
    columns = resolve_columns(
        ["item_name", "horizon", "forecast_valid_date", "predicted_retail_price_won_per_kg"]
    )

    assert columns["target_date"] == "forecast_valid_date"
    assert columns["predicted_price"] == "predicted_retail_price_won_per_kg"
    assert columns["item_name"] == "item_name"


def test_필수_컬럼이_없으면_즉시_실패한다():
    with pytest.raises(RuntimeError, match="target_date"):
        resolve_columns(["item_code", "predicted_price"])
    with pytest.raises(RuntimeError, match="predicted_price"):
        resolve_columns(["item_code", "target_date"])
    with pytest.raises(RuntimeError, match="item_code 또는 item_name"):
        resolve_columns(["target_date", "predicted_price"])


# ----------------------------------------------------------------------
# 행 변환
# ----------------------------------------------------------------------
def test_백엔드_계약_필드명으로_변환한다():
    fields = ("item_code", "target_date", "predicted_price", "signal", "confidence",
              "reason", "model_version", "source_name")
    rows, names = build_rows(
        fields,
        ("CABBAGE", "2026-09-20", "3150.456", "up", "82.5", "폭염 영향", "catboost-1.2.10", "nongdam-ai"),
    )

    items, rejected, _ = normalize_rows(
        rows, resolve_columns(names), MAPPING,
        base_date=date(2026, 9, 16), threshold_percent=2.0,
    )

    assert rejected == []
    assert items == [{
        "productCode": "cabbage",
        "baseDate": "2026-09-16",
        "targetDate": "2026-09-20",
        "predictedPrice": 3150.46,
        "signal": "UP",
        "confidence": 82.5,
        "reason": "폭염 영향",
        "sourceName": "nongdam-ai",
        "modelVersion": "catboost-1.2.10",
    }]


def test_품목명만_있어도_product_code를_찾는다():
    rows, names = build_rows(
        ("item_name", "forecast_valid_date", "predicted_retail_price_won_per_kg", "signal"),
        ("사과", "20260920", "5000", "STABLE"),
    )

    items, rejected, _ = normalize_rows(
        rows, resolve_columns(names), MAPPING,
        base_date=date(2026, 9, 16), threshold_percent=2.0,
    )

    assert rejected == []
    assert items[0]["productCode"] == "apple"
    assert items[0]["targetDate"] == "2026-09-20"


@pytest.mark.parametrize(
    ("predicted", "latest", "expected"),
    [
        (1030.0, 1000.0, "UP"),
        (970.0, 1000.0, "DOWN"),
        (1010.0, 1000.0, "STABLE"),
        (1020.0, 1000.0, "UP"),  # 임계값 경계는 UP 쪽에 포함한다
    ],
)
def test_signal이_없으면_최근_소매가_대비_변화율로_정한다(predicted, latest, expected):
    assert derive_signal(predicted, latest, 2.0) == expected


def test_signal도_최근가격도_없으면_지어내지_않고_제외한다():
    rows, names = build_rows(
        ("item_code", "target_date", "predicted_price"),
        ("CABBAGE", "2026-09-20", "3000"),
    )

    items, rejected, _ = normalize_rows(
        rows, resolve_columns(names), MAPPING,
        base_date=date(2026, 9, 16), threshold_percent=2.0,
    )

    assert items == []
    assert "signal" in rejected[0]["reason"]


def test_기준표에_없는_품목은_제외한다():
    rows, names = build_rows(
        ("item_code", "target_date", "predicted_price", "signal"),
        ("UNKNOWN_ITEM", "2026-09-20", "3000", "UP"),
    )

    items, rejected, _ = normalize_rows(
        rows, resolve_columns(names), MAPPING,
        base_date=date(2026, 9, 16), threshold_percent=2.0,
    )

    assert items == []
    assert "기준표에 없는 품목" in rejected[0]["reason"]


def test_과거로_향하는_예측과_음수_가격을_제외한다():
    fields = ("item_code", "target_date", "predicted_price", "signal")
    rows, names = build_rows(
        fields,
        ("CABBAGE", "2026-09-10", "3000", "UP"),   # base_date 이전
        ("RADISH", "2026-09-20", "-100", "DOWN"),  # 음수 가격
        ("APPLE", "2026-09-20", "0", "STABLE"),    # 0원
    )

    items, rejected, _ = normalize_rows(
        rows, resolve_columns(names), MAPPING,
        base_date=date(2026, 9, 16), threshold_percent=2.0,
    )

    assert items == []
    assert len(rejected) == 3


def test_confidence_범위를_벗어나면_제외한다():
    rows, names = build_rows(
        ("item_code", "target_date", "predicted_price", "signal", "confidence"),
        ("CABBAGE", "2026-09-20", "3000", "UP", "140"),
    )

    items, rejected, _ = normalize_rows(
        rows, resolve_columns(names), MAPPING,
        base_date=date(2026, 9, 16), threshold_percent=2.0,
    )

    assert items == []
    assert "confidence" in rejected[0]["reason"]


# 재학습 모델(catboost-20260923-v1)이 predictions.csv 에 내는 정확도·학습 기간 컬럼
ACCURACY_FIELDS = ("item_code", "target_date", "predicted_price", "signal", "confidence",
                   "validation_wape_percent", "training_data_start_date",
                   "training_data_end_date", "model_updated_at", "model_version")


def test_정확도_근거와_학습_기간을_백엔드_필드로_옮긴다():
    rows, names = build_rows(
        ACCURACY_FIELDS,
        ("CABBAGE", "2026-09-20", "3000", "UP", "93.23798730203181", "6.762012697968189",
         "2023-08-03", "2026-08-31", "2026-09-23T12:35:08+09:00", "catboost-20260923-v1"),
    )

    items, rejected, _ = normalize_rows(
        rows, resolve_columns(names), MAPPING,
        base_date=date(2026, 9, 16), threshold_percent=2.0,
    )

    assert rejected == []
    assert items[0]["confidence"] == 93.24
    assert items[0]["validationWapePercent"] == 6.76
    assert items[0]["trainingDataStartDate"] == "2023-08-03"
    assert items[0]["trainingDataEndDate"] == "2026-08-31"
    assert items[0]["modelUpdatedAt"] == "2026-09-23T12:35:08+09:00"


def test_재학습_전_모델처럼_정확도가_비면_필드를_보내지_않는다():
    rows, names = build_rows(
        ACCURACY_FIELDS,
        ("CABBAGE", "2026-09-20", "3000", "UP", "", "", "", "", "", "catboost-20260909-v1"),
    )

    items, rejected, _ = normalize_rows(
        rows, resolve_columns(names), MAPPING,
        base_date=date(2026, 9, 16), threshold_percent=2.0,
    )

    assert rejected == []
    for key in ("confidence", "validationWapePercent", "trainingDataStartDate",
                "trainingDataEndDate", "modelUpdatedAt"):
        assert key not in items[0]


@pytest.mark.parametrize(
    "wape, start, end, updated, expected",
    [
        ("-1", "2023-08-03", "2026-08-31", "2026-09-23T12:35:08+09:00", "validation_wape_percent"),
        ("6.7", "2026-08-31", "2023-08-03", "2026-09-23T12:35:08+09:00", "학습 시작일"),
        ("6.7", "2023/08/03", "2026-08-31", "2026-09-23T12:35:08+09:00", "학습 기간"),
        # 시간대가 없으면 한국시간인지 UTC 인지 알 수 없다
        ("6.7", "2023-08-03", "2026-08-31", "2026-09-23T12:35:08", "model_updated_at"),
    ],
)
def test_정확도_근거가_잘못되면_지어내지_않고_제외한다(wape, start, end, updated, expected):
    rows, names = build_rows(
        ACCURACY_FIELDS,
        ("CABBAGE", "2026-09-20", "3000", "UP", "93.3", wape, start, end, updated, "catboost-20260923-v1"),
    )

    items, rejected, _ = normalize_rows(
        rows, resolve_columns(names), MAPPING,
        base_date=date(2026, 9, 16), threshold_percent=2.0,
    )

    assert items == []
    assert expected in rejected[0]["reason"]


def test_같은_Upsert_키가_두_번_오면_제외한다():
    # 백엔드는 (product, base, target, model)로 Upsert 하므로 뒤엣것이 조용히 이긴다.
    # 어느 쪽이 맞는지 알 수 없으니 데이터 오류로 본다.
    fields = ("item_code", "target_date", "predicted_price", "signal", "model_version")
    rows, names = build_rows(
        fields,
        ("CABBAGE", "2026-09-20", "3000", "UP", "v1"),
        ("CABBAGE", "2026-09-20", "9999", "DOWN", "v1"),
    )

    items, rejected, _ = normalize_rows(
        rows, resolve_columns(names), MAPPING,
        base_date=date(2026, 9, 16), threshold_percent=2.0,
    )

    assert len(items) == 1
    assert items[0]["predictedPrice"] == 3000.0
    assert "중복" in rejected[0]["reason"]


def test_모델_버전이_다르면_중복이_아니다():
    fields = ("item_code", "target_date", "predicted_price", "signal", "model_version")
    rows, names = build_rows(
        fields,
        ("CABBAGE", "2026-09-20", "3000", "UP", "v1"),
        ("CABBAGE", "2026-09-20", "3100", "UP", "v2"),
    )

    items, rejected, _ = normalize_rows(
        rows, resolve_columns(names), MAPPING,
        base_date=date(2026, 9, 16), threshold_percent=2.0,
    )

    assert len(items) == 2
    assert rejected == []


def test_요청한_기준일과_다른_행을_제외한다():
    rows, names = build_rows(
        ("item_code", "base_date", "target_date", "predicted_price", "signal"),
        ("CABBAGE", "2026-09-15", "2026-09-20", "3000", "UP"),
    )

    items, rejected, _ = normalize_rows(
        rows, resolve_columns(names), MAPPING,
        base_date=date(2026, 9, 16), threshold_percent=2.0,
    )

    assert items == []
    assert "base_date" in rejected[0]["reason"]


def test_압축된_날짜_형식을_읽는다():
    assert parse_iso_date("20260916") == date(2026, 9, 16)
    assert parse_iso_date("2026-09-16") == date(2026, 9, 16)
    assert parse_iso_date("  2026-09-16 ") == date(2026, 9, 16)
    assert parse_iso_date("2026/09/16") is None
    assert parse_iso_date("") is None


# ----------------------------------------------------------------------
# 파트 파일 병합 · HDFS 읽기
# ----------------------------------------------------------------------
def test_파트_파일_헤더가_다르면_합치지_않는다():
    with pytest.raises(RuntimeError, match="헤더가 다릅니다"):
        merge_csv_documents([
            ("part-0.csv", "item_code,target_date\nCABBAGE,2026-09-20\n"),
            ("part-1.csv", "item_code,valid_date\nRADISH,2026-09-20\n"),
        ])


class FakeHdfsClient:
    def __init__(self, names, contents=None):
        self._names = names
        self._contents = contents or {}

    def list_status(self, path):
        return [{"pathSuffix": name} for name in self._names]

    def open_bytes(self, path):
        return self._contents[path.rsplit("/", 1)[-1]].encode("utf-8")


def test_BOM이_붙은_CSV도_컬럼을_찾는다():
    # catboost_price_forecaster 의 predictions.csv 는 utf-8-sig 로 저장된다.
    # BOM 을 떼지 않으면 첫 컬럼명이 "﻿as_of_date" 가 되어 조용히 실패한다.
    body = (
        "as_of_date,item_code,forecast_valid_date,predicted_retail_price_won_per_kg,signal\n"
        "2026-09-16,CABBAGE,2026-09-20,3000,UP\n"
    )
    client = FakeHdfsClient(["_SUCCESS", "part-0.csv"], {"part-0.csv": "﻿" + body})

    rows, fieldnames = read_hdfs_predictions(client, "/nongdam/prod/gold/predictions")

    assert fieldnames[0] == "as_of_date"
    items, rejected, _ = normalize_rows(
        rows, resolve_columns(fieldnames), MAPPING,
        base_date=date(2026, 9, 16), threshold_percent=2.0,
    )
    assert rejected == []
    assert items[0]["productCode"] == "cabbage"


def test_BOM이_붙은_기준표도_읽는다(tmp_path):
    path = tmp_path / "mapping.csv"
    path.write_text(
        "item_code,item_name,product_code\nCABBAGE,배추,cabbage\n",
        encoding="utf-8-sig",
    )

    by_code, _ = load_product_mapping(path)

    assert by_code == {"CABBAGE": "cabbage"}


def test_완료_표시가_없는_HDFS_경로는_읽지_않는다():
    client = FakeHdfsClient(["part-0.csv"])

    with pytest.raises(RuntimeError, match="완료 표시"):
        read_hdfs_predictions(client, "/nongdam/prod/gold/predictions/base_date=2026-09-16")


def test_SUCCESS가_있으면_CSV를_읽는다():
    client = FakeHdfsClient(
        ["_SUCCESS", "part-0.csv"],
        {"part-0.csv": "item_code,target_date,predicted_price\nCABBAGE,2026-09-20,3000\n"},
    )

    rows, fieldnames = read_hdfs_predictions(
        client, "/nongdam/prod/gold/predictions/base_date=2026-09-16"
    )

    assert fieldnames == ["item_code", "target_date", "predicted_price"]
    assert rows[0]["item_code"] == "CABBAGE"


def test_Smoke에서는_완료_표시를_건너뛸_수_있다():
    client = FakeHdfsClient(
        ["part-0.csv"],
        {"part-0.csv": "item_code,target_date,predicted_price\nCABBAGE,2026-09-20,3000\n"},
    )

    rows, _ = read_hdfs_predictions(client, "/nongdam/dev/gold/predictions", require_marker=False)

    assert len(rows) == 1


# ----------------------------------------------------------------------
# 전송
# ----------------------------------------------------------------------
class FakeResponse:
    def __init__(self, status_code, payload=None, text=""):
        self.status_code = status_code
        self.ok = 200 <= status_code < 300
        self._payload = payload or {}
        self.text = text

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json, "headers": headers})
        return self._responses.pop(0)


def test_서비스_계정_키를_헤더로_보낸다():
    session = FakeSession([FakeResponse(200, {"inserted": 1, "updated": 0, "total": 1})])

    post_batch(session, "http://main/api", "secret-key", [{"productCode": "cabbage"}],
               timeout=5, max_attempts=1, backoff_seconds=0)

    assert session.calls[0]["headers"]["PORTFOLIO_REDACTED_API_KEY_HEADER"] == "secret-key"
    assert session.calls[0]["json"] == {"items": [{"productCode": "cabbage"}]}


def test_서버_오류는_재시도하고_결국_성공한다():
    session = FakeSession([
        FakeResponse(503, text="unavailable"),
        FakeResponse(200, {"inserted": 2, "updated": 0, "total": 2}),
    ])

    result = post_batch(session, "http://main/api", "k", [{}],
                        timeout=5, max_attempts=3, backoff_seconds=0)

    assert result["inserted"] == 2
    assert len(session.calls) == 2


def test_계약_오류는_재시도하지_않는다():
    session = FakeSession([FakeResponse(400, text="productCode는 필수입니다.")])

    with pytest.raises(RuntimeError, match="거부"):
        post_batch(session, "http://main/api", "k", [{}],
                   timeout=5, max_attempts=3, backoff_seconds=0)

    assert len(session.calls) == 1


@pytest.mark.parametrize("status", [401, 403])
def test_인증_실패는_키_불일치를_짚어준다(status):
    session = FakeSession([FakeResponse(status, text="Forbidden")])

    with pytest.raises(RuntimeError, match="INTERNAL_API_KEY"):
        post_batch(session, "http://main/api", "wrong", [{}],
                   timeout=5, max_attempts=3, backoff_seconds=0)

    assert len(session.calls) == 1


def test_배치_크기로_나눠_보내고_합계를_모은다():
    session = FakeSession([
        FakeResponse(200, {"inserted": 2, "updated": 0, "total": 2}),
        FakeResponse(200, {"inserted": 0, "updated": 1, "total": 1}),
    ])
    items = [{"productCode": f"item-{index}"} for index in range(3)]

    totals = publish(
        items, api_base_url="http://main/", api_key="k", batch_size=2,
        timeout=5, max_attempts=1, backoff_seconds=0, session=session,
    )

    assert totals == {"inserted": 2, "updated": 1, "total": 3, "batches": 2}
    assert len(session.calls[0]["json"]["items"]) == 2
    assert len(session.calls[1]["json"]["items"]) == 1
    assert session.calls[0]["url"] == (
        "http://main/api/v1/internal/products/predictions/batch"
    )


# ----------------------------------------------------------------------
# 실제 기준표와 결합한 왕복 검증
# ----------------------------------------------------------------------
def test_36종_전체가_커밋된_기준표로_변환된다(tmp_path):
    with open("config/service_product_mapping.csv", encoding="utf-8") as file:
        scope = list(csv.DictReader(file))

    fields = ("item_code", "target_date", "predicted_price", "latest_retail_price")
    rows = [
        dict(zip(fields, (row["item_code"], "2026-09-20", "3000", "2900")))
        for row in scope
    ]

    items, rejected, _ = normalize_rows(
        rows,
        resolve_columns(list(fields)),
        load_product_mapping("config/service_product_mapping.csv"),
        base_date=date(2026, 9, 16),
        threshold_percent=2.0,
    )

    assert rejected == []
    assert len(items) == 36
    assert {item["signal"] for item in items} == {"UP"}
    assert len({item["productCode"] for item in items}) == 36


# ----------------------------------------------------------------------
# 1kg 환산이 안 된 품목
#
# 예측값은 모델이 기준가에 비율을 곱해 만들므로 기준가와 같은 단위로 나온다.
# 가격만 막고 예측을 내보내면 화면에 "사과 0원 / 예측 23,739원/kg" 이 뜬다.
# ----------------------------------------------------------------------
def test_환산_안_된_품목의_예측은_보내지_않는다():
    fieldnames = ["item_code", "base_date", "target_date", "predicted_price", "signal"]
    rows, names = build_rows(
        fieldnames,
        ("CABBAGE", "2026-09-21", "2026-09-22", "5142.27", "STABLE"),
        ("RADISH", "2026-09-21", "2026-09-22", "2153.0", "STABLE"),
    )

    items, rejected, excluded = normalize_rows(
        rows,
        resolve_columns(names),
        MAPPING,
        base_date=date(2026, 9, 21),
        threshold_percent=2.0,
        unconvertible_items={"CABBAGE"},
    )

    assert [item["productCode"] for item in items] == ["radish"]
    # 데이터가 틀린 게 아니라 아직 환산이 안 된 것이라 불량으로 세지 않는다.
    assert rejected == []
    assert excluded == [{"item_code": "CABBAGE"}]


def test_제외표가_비면_예측을_전부_보낸다():
    fieldnames = ["item_code", "base_date", "target_date", "predicted_price", "signal"]
    rows, names = build_rows(
        fieldnames, ("CABBAGE", "2026-09-21", "2026-09-22", "5142.27", "STABLE")
    )

    items, _, excluded = normalize_rows(
        rows,
        resolve_columns(names),
        MAPPING,
        base_date=date(2026, 9, 21),
        threshold_percent=2.0,
    )

    assert len(items) == 1
    assert excluded == []


def test_가격과_예측이_같은_제외표를_쓴다():
    """두 발행기가 서로 다른 표를 보면 한쪽만 막혀 화면이 어긋난다."""
    from mvp_pipeline import publish_service_prices, service_api

    assert publish_service_prices.load_unconvertible_items is service_api.load_unconvertible_items

    blocked = service_api.load_unconvertible_items(
        "config/price_unit_unconvertible_items.csv"
    )

    assert blocked == set()


# ----------------------------------------------------------------------
# 예측 근거(reason)
#
# 근거는 predictions.csv 가 아니라 predictions_api.json 에만 있다. 이 배선이
# 끊기면 화면의 "가격 변동 원인" 이 계속 비어 있다.
# ----------------------------------------------------------------------
def reason_payload():
    return [
        {
            "itemCode": "CABBAGE",
            "reason": {
                "summary": "종합 문장",
                "shortTerm": {
                    "targetDateFrom": "2026-09-22",
                    "targetDateTo": "2026-09-24",
                    "summary": "단기 문장",
                },
                "midTerm": {
                    "targetDateFrom": "2026-09-25",
                    "targetDateTo": "2026-09-28",
                    "summary": "중기 문장",
                },
            },
        }
    ]


def test_종합_문장을_예측_기간_전체에_펼친다():
    from mvp_pipeline.publish_service_predictions import load_reason_summaries

    summaries = load_reason_summaries(reason_payload())

    # 단기 3일 + 중기 4일 = 7일, 전부 종합 문장
    assert len(summaries) == 7
    assert set(summaries.values()) == {"종합 문장"}
    assert summaries[("CABBAGE", "2026-09-22")] == "종합 문장"
    assert summaries[("CABBAGE", "2026-09-28")] == "종합 문장"


def test_종합_문장이_없으면_기간_문장을_이어_붙인다():
    from mvp_pipeline.publish_service_predictions import load_reason_summaries

    payload = reason_payload()
    payload[0]["reason"].pop("summary")

    summaries = load_reason_summaries(payload)

    assert set(summaries.values()) == {"단기 문장 중기 문장"}


def test_문장이_하나도_없으면_건너뛴다():
    from mvp_pipeline.publish_service_predictions import load_reason_summaries

    payload = reason_payload()
    payload[0]["reason"].pop("summary")
    payload[0]["reason"]["shortTerm"].pop("summary")
    payload[0]["reason"]["midTerm"].pop("summary")

    assert load_reason_summaries(payload) == {}


def test_근거가_행마다_붙는다():
    fieldnames = ["item_code", "base_date", "target_date", "predicted_price", "signal"]
    rows, names = build_rows(
        fieldnames,
        ("CABBAGE", "2026-09-21", "2026-09-22", "5000", "STABLE"),
        ("CABBAGE", "2026-09-21", "2026-09-26", "5100", "STABLE"),
    )
    from mvp_pipeline.publish_service_predictions import load_reason_summaries

    items, rejected, _ = normalize_rows(
        rows,
        resolve_columns(names),
        MAPPING,
        base_date=date(2026, 9, 21),
        threshold_percent=2.0,
        reason_summaries=load_reason_summaries(reason_payload()),
    )

    assert rejected == []
    assert [item["reason"] for item in items] == ["종합 문장", "종합 문장"]


def test_근거가_없어도_적재는_된다():
    # 근거는 있으면 좋고 없어도 예측 자체는 올라가야 한다.
    fieldnames = ["item_code", "base_date", "target_date", "predicted_price", "signal"]
    rows, names = build_rows(
        fieldnames, ("CABBAGE", "2026-09-21", "2026-09-22", "5000", "STABLE")
    )

    items, rejected, _ = normalize_rows(
        rows,
        resolve_columns(names),
        MAPPING,
        base_date=date(2026, 9, 21),
        threshold_percent=2.0,
    )

    assert len(items) == 1
    assert "reason" not in items[0]


def test_근거_JSON이_없는_경로면_빈_표를_돌려준다():
    from mvp_pipeline.publish_service_predictions import read_hdfs_reasons

    class Empty:
        def list_status(self, path):
            return [{"pathSuffix": "predictions.csv"}]

    assert read_hdfs_reasons(Empty(), "/nongdam/prod/gold/predictions/base_date=x") == {}
