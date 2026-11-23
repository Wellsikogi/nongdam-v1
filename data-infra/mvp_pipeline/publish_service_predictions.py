"""HDFS 예측 Gold를 메인 서버 백엔드의 서비스 DB로 넘긴다.

데이터 서버와 메인 서버를 잇는 유일한 통로다. Main PostgreSQL에 직접 붙지 않고
백엔드의 배치 Upsert API만 호출한다. 자격증명이 서비스 계정 키 하나뿐이라
데이터 서버에 DB 비밀번호를 두지 않아도 된다.

    POST {api_base_url}/api/v1/internal/products/predictions/batch
    헤더: PORTFOLIO_REDACTED_API_KEY_HEADER

백엔드는 (product_id, base_date, target_date, model_version)으로 Upsert하므로
같은 날짜를 다시 실행해도 안전하다.
"""

import argparse
import csv
import io
import json
import os
import time
from datetime import date, datetime, timedelta
from pathlib import Path, PurePosixPath

import requests

from mvp_pipeline.common import (
    clean,
    configure_utf8_stdio,
    now_seoul_iso,
    parse_number,
    write_json,
)
from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env
from mvp_pipeline.service_api import load_unconvertible_items

BATCH_ENDPOINT = "/api/v1/internal/products/predictions/batch"
API_KEY_HEADER = "PORTFOLIO_REDACTED_API_KEY_HEADER"
VALID_SIGNALS = ("UP", "DOWN", "STABLE", "CAUTION")
COMPLETION_MARKERS = ("_SUCCESS", "_pipeline_manifest.json", "_upload_manifest.json")

# 예측 근거가 들어 있는 파일. predictions.csv 에는 reason 컬럼이 없다.
REASON_FILENAME = "predictions_api.json"

# 근거는 기간별로 나뉘어 있다. 단기는 D+1~3, 중기는 D+4~7.
REASON_PERIODS = ("shortTerm", "midTerm")

# AI 산출 CSV의 컬럼명이 아직 확정 전이라 별칭을 허용한다. 새 이름이 생기면
# 여기만 늘리면 되고, 필수 컬럼이 하나도 안 잡히면 즉시 실패한다.
COLUMN_ALIASES = {
    "item_code": ("item_code", "product_item_code"),
    "item_name": ("item_name", "품목명"),
    "base_date": ("base_date", "as_of_date", "latest_as_of_date"),
    "target_date": ("target_date", "forecast_valid_date"),
    "predicted_price": (
        "predicted_price",
        "predicted_retail_price_won_per_kg",
        "predicted_retail_price",
    ),
    "signal": ("signal", "direction"),
    # 품목별 예측 정확도 = max(0, 100 - 검증 WAPE). 신뢰확률이 아니다(catboost_price_forecaster/output.md).
    "confidence": ("confidence", "confidence_percent"),
    # 정확도의 근거와 모델 학습 기간. 재학습된 모델(catboost-20260923-v1~)만 채운다.
    "validation_wape_percent": ("validation_wape_percent",),
    "training_data_start_date": ("training_data_start_date",),
    "training_data_end_date": ("training_data_end_date",),
    "model_updated_at": ("model_updated_at",),
    "reason": ("reason",),
    "model_version": ("model_version", "model_ver"),
    "source_name": ("source_name", "source"),
    "latest_price": (
        # catboost_price_forecaster 가 예측 기준으로 삼는 컬럼명
        # (model_config["target_baseline_column"]). AI 쪽에서 이름을 바꾸지 않고
        # 출력에 포함만 하면 되도록 그대로 받는다.
        "retail_latest_available",
        "latest_retail_price",
        "latest_retail_price_won_per_kg",
        "recent_retail_price",
    ),
}


# ----------------------------------------------------------------------
# 기준표
# ----------------------------------------------------------------------
def load_product_mapping(path):
    """item_code·item_name을 백엔드 product_code로 옮기는 기준표를 읽는다."""
    # Excel 로 편집된 CSV 는 BOM 이 붙는다. utf-8-sig 는 BOM 이 없어도 그대로 읽는다.
    with Path(path).open(encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    if not rows:
        raise RuntimeError(f"품목 매핑 기준표가 비어 있습니다: {path}")

    by_code, by_name = {}, {}
    for row in rows:
        product_code = clean(row.get("product_code"))
        if not product_code:
            raise RuntimeError(f"product_code가 비어 있는 행이 있습니다: {row}")
        item_code = clean(row.get("item_code"))
        item_name = clean(row.get("item_name"))
        if item_code:
            by_code[item_code] = product_code
        if item_name:
            by_name[item_name] = product_code
    return by_code, by_name


def resolve_columns(fieldnames):
    """실제 CSV 헤더를 표준 이름으로 매핑한다."""
    available = {clean(name): name for name in (fieldnames or []) if clean(name)}
    resolved = {}
    for canonical, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in available:
                resolved[canonical] = available[alias]
                break

    if "target_date" not in resolved:
        raise RuntimeError("예측 CSV에 target_date(또는 forecast_valid_date) 컬럼이 없습니다.")
    if "predicted_price" not in resolved:
        raise RuntimeError(
            "예측 CSV에 predicted_price(또는 predicted_retail_price_won_per_kg) 컬럼이 없습니다."
        )
    if "item_code" not in resolved and "item_name" not in resolved:
        raise RuntimeError("예측 CSV에 item_code 또는 item_name 컬럼이 필요합니다.")
    return resolved


# ----------------------------------------------------------------------
# 행 정규화
# ----------------------------------------------------------------------
def parse_iso_date(value):
    text = clean(value)
    if not text:
        return None
    # AI 산출물이 20260916 형태로 나올 수도 있다.
    if len(text) == 8 and text.isdigit():
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def parse_iso_datetime(value):
    """'2026-09-23T12:35:08+09:00' -> datetime. 시간대가 없으면 None — 백엔드가 OffsetDateTime 이다."""
    text = clean(value)
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def derive_signal(predicted_price, latest_price, threshold_percent):
    """AI가 방향을 주지 않으면 최근 소매가 대비 변화율로 정한다."""
    if latest_price is None or latest_price <= 0:
        return None
    change_percent = (predicted_price - latest_price) / latest_price * 100
    if change_percent >= threshold_percent:
        return "UP"
    if change_percent <= -threshold_percent:
        return "DOWN"
    return "STABLE"


def normalize_rows(
    rows, columns, mapping, *, base_date, threshold_percent, unconvertible_items=(),
    reason_summaries=None,
):
    """CSV 행을 백엔드 계약 형태로 바꾸고, 못 쓰는 행은 사유와 함께 걸러낸다.

    unconvertible_items 는 1kg 환산이 안 된 품목이다. 예측값은 모델이 그 품목의
    기준가(개·포기당 가격)에 비율을 곱해 만들므로 기준가와 같은 단위로 나온다.
    가격은 막고 예측만 내보내면 화면에 "사과 0원 / 예측 23,739원/kg" 같은 앞뒤
    안 맞는 값이 뜬다. 가격 쪽(publish_service_prices)과 같은 기준으로 막는다.
    """
    by_code, by_name = mapping
    blocked = set(unconvertible_items)
    reasons = reason_summaries or {}
    items, rejected, excluded = [], [], []
    seen = {}

    def value(row, canonical):
        column = columns.get(canonical)
        return row.get(column) if column else None

    for index, row in enumerate(rows, start=1):

        def reject(reason):
            rejected.append({"row": index, "reason": reason, "source": dict(row)})

        item_code = clean(value(row, "item_code"))
        item_name = clean(value(row, "item_name"))
        product_code = by_code.get(item_code) or by_name.get(item_name)
        if not product_code:
            reject(f"기준표에 없는 품목입니다: item_code={item_code!r}, item_name={item_name!r}")
            continue

        if item_code in blocked:
            # 데이터가 틀린 게 아니라 아직 1kg 환산이 안 된 것이라 불량과 섞지 않는다.
            excluded.append({"item_code": item_code})
            continue

        row_base_date = parse_iso_date(value(row, "base_date")) or base_date
        if row_base_date is None:
            reject("base_date를 정할 수 없습니다. --base-date를 지정하세요.")
            continue
        if base_date is not None and row_base_date != base_date:
            reject(f"base_date가 요청과 다릅니다: {row_base_date} != {base_date}")
            continue

        target_text = clean(value(row, "target_date"))
        target_date = parse_iso_date(target_text)
        if target_date is None:
            reject(f"target_date 형식이 잘못됐습니다: {target_text!r}")
            continue
        if target_date < row_base_date:
            reject(f"target_date({target_date})가 base_date({row_base_date})보다 빠릅니다.")
            continue

        price_text = clean(value(row, "predicted_price"))
        predicted_price = parse_number(price_text)
        if predicted_price is None or predicted_price <= 0:
            reject(f"predicted_price가 유효하지 않습니다: {price_text!r}")
            continue

        signal = clean(value(row, "signal")).upper() or None
        if signal is None:
            signal = derive_signal(
                predicted_price,
                parse_number(value(row, "latest_price")),
                threshold_percent,
            )
        if signal not in VALID_SIGNALS:
            reject(
                f"signal을 정할 수 없습니다. {VALID_SIGNALS} 중 하나를 주거나 "
                "최근 소매가(latest_retail_price) 컬럼을 포함하세요."
            )
            continue

        confidence = parse_number(value(row, "confidence"))
        if confidence is not None and not 0 <= confidence <= 100:
            reject(f"confidence는 0~100이어야 합니다: {confidence}")
            continue

        wape_text = clean(value(row, "validation_wape_percent"))
        validation_wape = parse_number(wape_text)
        if wape_text and (validation_wape is None or validation_wape < 0):
            reject(f"validation_wape_percent가 유효하지 않습니다: {wape_text!r}")
            continue

        # 학습 기간·갱신 시각은 비어 있으면 옛 모델이라 넘어가지만, 적혀 있는데 못 읽으면
        # 화면에 "학습 데이터 ~까지" 가 틀리게 나가므로 행을 뺀다.
        start_text = clean(value(row, "training_data_start_date"))
        end_text = clean(value(row, "training_data_end_date"))
        training_start, training_end = parse_iso_date(start_text), parse_iso_date(end_text)
        if (start_text and training_start is None) or (end_text and training_end is None):
            reject(f"학습 기간 형식이 잘못됐습니다: {start_text!r} ~ {end_text!r}")
            continue
        if training_start and training_end and training_start > training_end:
            reject(f"학습 시작일({training_start})이 종료일({training_end})보다 늦습니다.")
            continue

        updated_text = clean(value(row, "model_updated_at"))
        model_updated_at = parse_iso_datetime(updated_text)
        if updated_text and model_updated_at is None:
            reject(f"model_updated_at 형식이 잘못됐습니다(시간대 포함 ISO-8601): {updated_text!r}")
            continue

        model_version = clean(value(row, "model_version")) or None
        key = (product_code, row_base_date.isoformat(), target_date.isoformat(), model_version)
        if key in seen:
            # 같은 키가 두 번 오면 백엔드 Upsert가 뒤엣것으로 조용히 덮어쓴다.
            # 어느 쪽이 맞는지 여기서 알 수 없으므로 데이터 오류로 본다.
            reject(f"{seen[key]}행과 키가 중복됩니다: {key}")
            continue
        seen[key] = index

        item = {
            "productCode": product_code,
            "baseDate": row_base_date.isoformat(),
            "targetDate": target_date.isoformat(),
            "predictedPrice": round(predicted_price, 2),
            "signal": signal,
        }
        if confidence is not None:
            item["confidence"] = round(confidence, 2)
        if validation_wape is not None:
            item["validationWapePercent"] = round(validation_wape, 2)
        if training_start:
            item["trainingDataStartDate"] = training_start.isoformat()
        if training_end:
            item["trainingDataEndDate"] = training_end.isoformat()
        if model_updated_at:
            item["modelUpdatedAt"] = model_updated_at.isoformat()
        # predictions.csv 에는 reason 컬럼이 없다(pipeline 이 떼고 내보낸다).
        # 근거는 predictions_api.json 에 기간별로 들어 있어 거기서 가져온다.
        reason = clean(value(row, "reason")) or reasons.get(
            (item_code, target_date.isoformat()), ""
        )
        if reason:
            item["reason"] = reason
        source_name = clean(value(row, "source_name"))
        if source_name:
            item["sourceName"] = source_name
        if model_version:
            item["modelVersion"] = model_version
        items.append(item)

    return items, rejected, excluded


# ----------------------------------------------------------------------
# 입력 읽기
# ----------------------------------------------------------------------
def read_csv_text(text):
    reader = csv.DictReader(io.StringIO(text))
    return list(reader), reader.fieldnames


def merge_csv_documents(documents):
    """여러 파트 파일을 한 표로 합친다. 헤더가 서로 다르면 즉시 실패한다."""
    merged, fieldnames = [], None
    for name, text in documents:
        rows, names = read_csv_text(text)
        if not names:
            raise RuntimeError(f"헤더가 없는 예측 CSV입니다: {name}")
        if fieldnames is None:
            fieldnames = list(names)
        elif list(names) != fieldnames:
            raise RuntimeError(f"파트 파일 간 헤더가 다릅니다: {name}의 {list(names)} != {fieldnames}")
        merged.extend(rows)
    return merged, fieldnames


def read_local_predictions(root):
    root = Path(root)
    files = sorted(root.glob("*.csv")) if root.is_dir() else [root]
    if not files:
        raise RuntimeError(f"예측 CSV를 찾지 못했습니다: {root}")
    return merge_csv_documents(
        [(f.name, f.read_text(encoding="utf-8-sig")) for f in files]
    )


def load_reason_summaries(payload):
    """예측 근거 JSON을 (품목, 대상일) → 근거 문장으로 펼친다.

    근거는 품목마다 단기(D+1~3)·중기(D+4~7) 두 덩어리로 나뉘어 있고, 그 둘을
    합친 종합 summary 도 따로 있다. 백엔드는 (품목, 대상일)마다 한 행이므로
    어느 문장을 넣을지 골라야 한다. **종합 summary 를 전 행에 넣는다.**

    화면의 "가격 변동 원인" 이 차트 옆이 아니라 아래 독립 섹션이고 예측 7일
    전체를 설명하는 자리라, 특정 기간 문장을 고르면 자의적이다(지금까지는
    getForecast 가 마지막 대상일 행을 읽어 중기 문장만 떴다). 게다가 35품목 중
    28품목은 단기와 중기의 요인이 서로 달라서, 종합 문장이 중복이 아니라 정보를
    두 배로 담는다.

    기간별 문장은 HDFS 의 predictions_api.json 에 그대로 남아 있으므로, 나중에
    일자별 근거 화면을 만들면 그때 다시 적재하면 된다.
    """
    summaries = {}
    for entry in payload or []:
        item_code = clean(entry.get("itemCode"))
        reason = entry.get("reason") or {}
        if not item_code or not isinstance(reason, dict):
            continue

        periods = [reason.get(name) or {} for name in REASON_PERIODS]
        starts = [parse_iso_date(p.get("targetDateFrom")) for p in periods]
        ends = [parse_iso_date(p.get("targetDateTo")) for p in periods]
        covered = [d for d in starts + ends if d is not None]
        if not covered:
            continue

        overall = clean(reason.get("summary"))
        if not overall:
            # 종합이 없으면 기간 문장을 이어 붙인다. 하나도 없으면 건너뛴다.
            overall = " ".join(
                s for s in (clean(p.get("summary")) for p in periods) if s
            )
        if not overall:
            continue

        current, last = min(covered), max(covered)
        while current <= last:
            summaries[(item_code, current.isoformat())] = overall
            current += timedelta(days=1)
    return summaries


def read_local_reasons(root):
    """근거 JSON이 없으면 빈 표를 돌려준다. 근거는 있으면 좋고 없어도 적재는 된다."""
    root = Path(root)
    path = root / REASON_FILENAME if root.is_dir() else root.parent / REASON_FILENAME
    if not path.is_file():
        return {}
    return load_reason_summaries(json.loads(path.read_text(encoding="utf-8")))


def read_hdfs_reasons(client, hdfs_path):
    listing = client.list_status(hdfs_path) or []
    if REASON_FILENAME not in {entry.get("pathSuffix") for entry in listing}:
        return {}
    content = client.open_bytes(str(PurePosixPath(hdfs_path) / REASON_FILENAME))
    return load_reason_summaries(json.loads(content.decode("utf-8-sig")))


def read_hdfs_predictions(client, hdfs_path, *, require_marker=True):
    listing = client.list_status(hdfs_path)
    if not listing:
        raise RuntimeError(f"HDFS 예측 경로가 비어 있거나 없습니다: {hdfs_path}")

    names = {entry.get("pathSuffix") for entry in listing}
    if require_marker and not names & set(COMPLETION_MARKERS):
        raise RuntimeError(
            f"완료 표시({', '.join(COMPLETION_MARKERS)})가 없습니다. "
            f"아직 적재 중이거나 검증이 끝나지 않은 경로입니다: {hdfs_path}"
        )

    csv_names = sorted(name for name in names if name and name.lower().endswith(".csv"))
    if not csv_names:
        raise RuntimeError(f"HDFS 예측 경로에 CSV가 없습니다: {hdfs_path}")

    documents = []
    for name in csv_names:
        content = client.open_bytes(str(PurePosixPath(hdfs_path) / name))
        # catboost_price_forecaster 의 predictions.csv 는 utf-8-sig 로 저장된다.
        # BOM 을 떼지 않으면 첫 컬럼명이 "﻿as_of_date" 가 되어 컬럼을 못 찾는다.
        documents.append((name, content.decode("utf-8-sig")))
    return merge_csv_documents(documents)


# ----------------------------------------------------------------------
# 전송
# ----------------------------------------------------------------------
def chunked(items, size):
    for start in range(0, len(items), size):
        yield items[start : start + size]


def post_batch(session, url, api_key, items, *, timeout, max_attempts, backoff_seconds):
    payload = {"items": items}
    headers = {API_KEY_HEADER: api_key} if api_key else {}
    last_error = None

    for attempt in range(1, max_attempts + 1):
        try:
            response = session.post(url, json=payload, headers=headers, timeout=timeout)
        except requests.RequestException as error:
            last_error = f"연결 실패: {error}"
        else:
            if response.ok:
                return response.json()
            body = clean(response.text)[:400]
            if response.status_code in (401, 403):
                raise RuntimeError(
                    f"서비스 계정 인증 실패({response.status_code}). 메인 서버의 "
                    f"INTERNAL_API_KEY와 데이터 서버의 키가 같은지 확인하세요. 응답: {body}"
                )
            if 400 <= response.status_code < 500:
                # 계약 오류는 재시도해도 결과가 같다.
                raise RuntimeError(f"요청이 거부됐습니다({response.status_code}): {body}")
            last_error = f"HTTP {response.status_code}: {body}"

        if attempt < max_attempts:
            time.sleep(backoff_seconds * attempt)

    raise RuntimeError(f"배치 전송을 {max_attempts}회 시도했으나 실패했습니다. 마지막 오류: {last_error}")


def publish(
    items,
    *,
    api_base_url,
    api_key,
    batch_size,
    timeout,
    max_attempts,
    backoff_seconds,
    session=None,
):
    url = api_base_url.rstrip("/") + BATCH_ENDPOINT
    session = session or requests.Session()
    totals = {"inserted": 0, "updated": 0, "total": 0, "batches": 0}

    for batch in chunked(items, batch_size):
        result = post_batch(
            session,
            url,
            api_key,
            batch,
            timeout=timeout,
            max_attempts=max_attempts,
            backoff_seconds=backoff_seconds,
        )
        totals["inserted"] += int(result.get("inserted") or 0)
        totals["updated"] += int(result.get("updated") or 0)
        totals["total"] += int(result.get("total") or 0)
        totals["batches"] += 1
        print(
            f"  배치 {totals['batches']}: {len(batch)}건 전송 → "
            f"신규 {result.get('inserted')} / 갱신 {result.get('updated')}"
        )
    return totals


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
def build_parser():
    parser = argparse.ArgumentParser(description="HDFS 예측 Gold를 백엔드 서비스 DB로 발행한다.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--hdfs-path", help="예측 CSV가 있는 HDFS 디렉터리")
    source.add_argument("--local-root", help="로컬 예측 CSV 디렉터리 또는 파일 (검증용)")

    parser.add_argument("--base-date", help="예측 기준일(YYYY-MM-DD). 지정하면 행과 대조한다.")
    parser.add_argument("--mapping", default="config/service_product_mapping.csv")
    parser.add_argument(
        "--unconvertible-items",
        default="config/price_unit_unconvertible_items.csv",
        help="1kg 환산이 안 돼 적재에서 빼는 품목표. 가격 발행기와 같은 파일을 쓴다.",
    )
    parser.add_argument(
        "--allow-unconvertible",
        action="store_true",
        help="환산 안 된 품목의 예측도 보낸다. 값이 개·포기 단위라 검증용으로만.",
    )
    parser.add_argument("--api-base-url", default=os.getenv("NONGDAM_API_BASE_URL", ""))
    parser.add_argument(
        "--api-key-env",
        default="PORTFOLIO_REDACTED_API_KEY_ENV",
        help="서비스 계정 키가 담긴 환경변수 이름. 키 자체를 인자로 받지 않는다.",
    )
    parser.add_argument("--batch-size", type=int, default=200)
    parser.add_argument("--timeout-seconds", type=float, default=30.0)
    parser.add_argument("--max-attempts", type=int, default=4)
    parser.add_argument("--backoff-seconds", type=float, default=3.0)
    parser.add_argument(
        "--signal-threshold-percent",
        type=float,
        default=2.0,
        help="signal 컬럼이 없을 때 UP/DOWN으로 볼 최소 변화율.",
    )
    parser.add_argument(
        "--max-rejected-ratio",
        type=float,
        default=0.0,
        help="허용할 최대 불량 행 비율. 기본 0이면 한 행이라도 불량이면 중단한다.",
    )
    parser.add_argument(
        "--allow-missing-marker",
        action="store_true",
        help="_SUCCESS 등 완료 표시 없이도 읽는다. Smoke 전용.",
    )
    parser.add_argument(
        "--status-report",
        default="data/mvp/quality/service_prediction_sync_status.json",
    )
    parser.add_argument("--dry-run", action="store_true", help="검증만 하고 전송하지 않는다.")
    return parser


def main(argv=None):
    configure_utf8_stdio()
    args = build_parser().parse_args(argv)

    base_date = parse_iso_date(args.base_date) if args.base_date else None
    if args.base_date and base_date is None:
        raise SystemExit(f"--base-date 형식이 잘못됐습니다: {args.base_date}")

    mapping = load_product_mapping(args.mapping)

    if args.hdfs_path:
        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        rows, fieldnames = read_hdfs_predictions(
            client, args.hdfs_path, require_marker=not args.allow_missing_marker
        )
        reason_summaries = read_hdfs_reasons(client, args.hdfs_path)
        source = args.hdfs_path
    else:
        rows, fieldnames = read_local_predictions(args.local_root)
        reason_summaries = read_local_reasons(args.local_root)
        source = str(args.local_root)

    # 가격 발행기와 같은 표를 쓴다. 한쪽만 막으면 화면에
    # "사과 0원 / 예측 23,739원/kg" 처럼 앞뒤가 안 맞는다.
    unconvertible = set()
    if not args.allow_unconvertible:
        unconvertible = {
            item_code
            for item_code, market in load_unconvertible_items(args.unconvertible_items)
            if market == "retail"
        }

    columns = resolve_columns(fieldnames)
    items, rejected, excluded = normalize_rows(
        rows,
        columns,
        mapping,
        base_date=base_date,
        threshold_percent=args.signal_threshold_percent,
        unconvertible_items=unconvertible,
        reason_summaries=reason_summaries,
    )

    print(
        f"원본 {len(rows)}행 → 유효 {len(items)}건, 불량 {len(rejected)}건, "
        f"단위미환산 제외 {len(excluded)}건 ({source})"
    )
    if excluded:
        codes = sorted({entry["item_code"] for entry in excluded})
        print(f"  1kg 환산 안 돼 뺀 품목 {len(codes)}종: {', '.join(codes)}")
    with_reason = sum(1 for item in items if item.get("reason"))
    if with_reason:
        print(f"  예측 근거 채움 {with_reason}/{len(items)}건")
    else:
        print(f"  ⚠ 예측 근거 없음 — {REASON_FILENAME} 이 적재 경로에 있는지 확인하세요.")
    for entry in rejected[:10]:
        print(f"  제외 {entry['row']}행: {entry['reason']}")
    if len(rejected) > 10:
        print(f"  ... 외 {len(rejected) - 10}건은 상태보고서를 확인하세요.")

    report = {
        "generated_at": now_seoul_iso(),
        "source": source,
        "base_date": base_date.isoformat() if base_date else None,
        "rows_read": len(rows),
        "rows_valid": len(items),
        "rows_rejected": len(rejected),
        "rejected": rejected,
        "rows_with_reason": sum(1 for item in items if item.get("reason")),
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
        finish("failed", "전송할 예측이 없습니다.")
        raise SystemExit("전송할 예측이 없습니다.")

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

    totals = publish(
        items,
        api_base_url=args.api_base_url,
        api_key=api_key,
        batch_size=args.batch_size,
        timeout=args.timeout_seconds,
        max_attempts=args.max_attempts,
        backoff_seconds=args.backoff_seconds,
    )
    report.update(totals)
    print(
        f"완료: 총 {totals['total']}건 "
        f"(신규 {totals['inserted']} / 갱신 {totals['updated']}), 배치 {totals['batches']}회"
    )
    finish("succeeded")
    return report


if __name__ == "__main__":
    main()
