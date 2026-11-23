"""Distinguish an empty operational price survey from a broken price input."""

import json


def no_operational_price_marker(root, day):
    return (
        f"{root.rstrip('/')}/quality/bronze/prices/date={day}/no_operational_price.json"
    )


def inspect_operational_price_rows(content, item_scope, day):
    payload = json.loads(content)
    if not isinstance(payload, dict):
        raise RuntimeError("가격 Bronze 원본이 객체가 아닙니다.")
    metadata = payload.get("metadata")
    if not isinstance(metadata, dict) or (
        metadata.get("start_date") != day.replace("-", "")
        or metadata.get("end_date") != day.replace("-", "")
    ):
        raise RuntimeError("가격 Bronze 원본의 조사일이 처리 날짜와 다릅니다.")
    retail = payload.get("retail_rows")
    wholesale = payload.get("wholesale_rows")
    if not isinstance(retail, list) or not isinstance(wholesale, list):
        raise RuntimeError("가격 Bronze 원본의 소매·중도매 행이 배열이 아닙니다.")
    active_codes = {code for item in item_scope for code in item["price_item_codes"]}
    if not active_codes:
        raise RuntimeError("활성 운영 품목의 가격 코드가 비어 있습니다.")
    if any(not isinstance(row, dict) for row in retail + wholesale):
        raise RuntimeError("가격 Bronze 원본에 객체가 아닌 행이 있습니다.")
    return {
        "date": day,
        "retail_source_rows": len(retail),
        "wholesale_source_rows": len(wholesale),
        "retail_operational_rows": sum(
            str(row.get("item_cd", "")).strip() in active_codes for row in retail
        ),
        "wholesale_operational_rows": sum(
            str(row.get("item_cd", "")).strip() in active_codes for row in wholesale
        ),
    }


def has_operational_price_rows(summary):
    return bool(
        summary["retail_operational_rows"] or summary["wholesale_operational_rows"]
    )


def record_no_operational_price(client, root, summary):
    path = no_operational_price_marker(root, summary["date"])
    client.mkdirs(path.rsplit("/", 1)[0])
    client.create_bytes(
        path,
        json.dumps(
            {"status": "NO_OPERATIONAL_PRICE", **summary},
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8"),
        overwrite=True,
    )
    return path
