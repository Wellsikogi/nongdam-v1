"""데이터 서버 → 메인 서버 백엔드로 나가는 공통 배선.

예측(publish_service_predictions)과 가격(publish_service_prices)이 같은 방식으로
백엔드의 내부 배치 API를 호출한다. 재시도·인증·CSV 읽기처럼 둘이 똑같이 하는
일만 여기 모은다. 무엇을 보낼지(컬럼 해석·정규화)는 각 발행기가 알아서 한다.

    POST {api_base_url}/api/v1/internal/products/{prices|predictions}/batch
    헤더: PORTFOLIO_REDACTED_API_KEY_HEADER
"""

import csv
import io
import time
from pathlib import Path, PurePosixPath

import requests

from mvp_pipeline.common import clean

API_KEY_HEADER = "PORTFOLIO_REDACTED_API_KEY_HEADER"

# 적재가 끝났음을 알리는 표시. 이 중 하나라도 있어야 읽는다.
COMPLETION_MARKERS = ("_SUCCESS", "_pipeline_manifest.json", "_upload_manifest.json")

# 환산 제외표에서 인정하는 시장 이름.
KNOWN_MARKETS = ("retail", "wholesale")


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


def load_unconvertible_items(path):
    """1kg 환산이 안 된 (품목, 시장) 조합을 읽는다.

    KAMIS 의 환산가격(exmn_dd_cnvs_prc)은 g 단위만 kg 로 바꿔 준다. `개`·`포기`
    처럼 무게를 알 수 없는 단위는 원본 가격이 그대로 남는데, 파이프라인은 그
    값을 price_won_per_kg 라는 이름으로 넘긴다. 그래서 사과가 22,936원/kg
    (실제로는 10개들이 상자 값)처럼 몇 배 부풀려 보인다.

    가격 계약(docs/price/PRICE_DATA_CONTRACT.md)이 "1kg당 가격을 산출할 수
    없는 데이터는 임의의 가격으로 적재하지 않는다"고 못 박았으므로 가격과 예측
    양쪽이 같은 표로 막는다. 한쪽만 막으면 화면에 "사과 0원 / 예측 23,739원/kg"
    처럼 앞뒤가 안 맞는 값이 뜬다. 품목별 개당 무게 기준표가 생겨 Silver 가
    제대로 환산하기 시작하면 이 표를 비우면 된다.
    """
    path = Path(path)
    if not path.is_file():
        return set()
    with path.open(encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    blocked = set()
    for row in rows:
        item_code = clean(row.get("item_code"))
        market = clean(row.get("market")).lower()
        if not item_code or market not in KNOWN_MARKETS:
            continue
        blocked.add((item_code, market))
    return blocked


# ----------------------------------------------------------------------
# CSV 읽기
# ----------------------------------------------------------------------
def read_csv_text(text):
    reader = csv.DictReader(io.StringIO(text))
    return list(reader), reader.fieldnames


def merge_csv_documents(documents, *, kind="CSV"):
    """여러 파트 파일을 한 표로 합친다. 헤더가 서로 다르면 즉시 실패한다."""
    merged, fieldnames = [], None
    for name, text in documents:
        rows, names = read_csv_text(text)
        if not names:
            raise RuntimeError(f"헤더가 없는 {kind}입니다: {name}")
        if fieldnames is None:
            fieldnames = list(names)
        elif list(names) != fieldnames:
            raise RuntimeError(f"파트 파일 간 헤더가 다릅니다: {name}의 {list(names)} != {fieldnames}")
        merged.extend(rows)
    return merged, fieldnames


def read_local_csv(root, *, kind="CSV"):
    root = Path(root)
    files = sorted(root.glob("*.csv")) if root.is_dir() else [root]
    if not files:
        raise RuntimeError(f"{kind}를 찾지 못했습니다: {root}")
    return merge_csv_documents(
        [(f.name, f.read_text(encoding="utf-8-sig")) for f in files], kind=kind
    )


def read_hdfs_csv(client, hdfs_path, *, require_marker=True, kind="CSV"):
    listing = client.list_status(hdfs_path)
    if not listing:
        raise RuntimeError(f"HDFS 경로가 비어 있거나 없습니다: {hdfs_path}")

    names = {entry.get("pathSuffix") for entry in listing}
    if require_marker and not names & set(COMPLETION_MARKERS):
        raise RuntimeError(
            f"완료 표시({', '.join(COMPLETION_MARKERS)})가 없습니다. "
            f"아직 적재 중이거나 검증이 끝나지 않은 경로입니다: {hdfs_path}"
        )

    csv_names = sorted(name for name in names if name and name.lower().endswith(".csv"))
    if not csv_names:
        raise RuntimeError(f"HDFS 경로에 CSV가 없습니다: {hdfs_path}")

    documents = []
    for name in csv_names:
        content = client.open_bytes(str(PurePosixPath(hdfs_path) / name))
        # Gold CSV 는 utf-8-sig 로 저장된다. BOM 을 떼지 않으면 첫 컬럼명이
        # "﻿date" 가 되어 컬럼을 못 찾는다.
        documents.append((name, content.decode("utf-8-sig")))
    return merge_csv_documents(documents, kind=kind)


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


def count_from(result, name):
    """배치 응답에서 건수를 읽는다.

    두 내부 API 가 같은 뜻을 다른 이름으로 돌려준다. 예측은
    inserted/updated/total, 가격은 insertedCount/updatedCount/totalCount 다.
    한쪽 이름만 읽으면 적재가 멀쩡히 끝났는데도 리포트에 0 이 찍힌다.
    """
    for key in (name, f"{name}Count"):
        if result.get(key) is not None:
            return int(result[key])
    return 0


def publish_batches(
    items,
    *,
    api_base_url,
    endpoint,
    api_key,
    batch_size,
    timeout,
    max_attempts,
    backoff_seconds,
    session=None,
):
    url = api_base_url.rstrip("/") + endpoint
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
        inserted = count_from(result, "inserted")
        updated = count_from(result, "updated")
        totals["inserted"] += inserted
        totals["updated"] += updated
        totals["total"] += count_from(result, "total")
        totals["batches"] += 1
        print(
            f"  배치 {totals['batches']}: {len(batch)}건 전송 → "
            f"신규 {inserted} / 갱신 {updated}"
        )
    return totals
