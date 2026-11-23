"""입력 번들로 CatBoost 추론을 돌리고 결과를 HDFS 예측 Gold 에 올린다.

`catboost_price_forecaster` 의 `predict.py` 는 쓰지 않는다. 그 파일은 맨 위에서
`.venv` 활성화를 강제해(predict.py:14) 컨테이너에서 바로 SystemExit 된다.
실제 로직은 `agri_forecast.pipeline.predict_pipeline` 에 있고 import 가 깨끗해서
그 함수만 직접 부른다. AI 담당자 코드는 읽기 전용으로 마운트되며 수정하지 않는다.

적재가 끝나면 `publish_path` 가 목적지에 `_upload_manifest.json` 을 만든다. 이
파일이 `publish_service_predictions.COMPLETION_MARKERS` 에 들어 있으므로 별도로
`_SUCCESS` 를 만들 필요가 없다. 적재 도중에는 manifest 가 없으니, 뒤따르는
동기화 DAG 가 반쪽짜리 결과를 읽어 갈 일도 없다.
"""

import argparse
import sys
from pathlib import Path

from mvp_pipeline.common import configure_utf8_stdio, now_seoul_iso, write_json
from mvp_pipeline.hdfs_storage import (
    WebHdfsClient,
    hdfs_settings_from_env,
    publish_path,
)

# 예측기가 만드는 파일 중 서비스 적재와 추적에 필요한 것만 올린다.
#
# predictions_api.json 은 200KB 가 넘어 한동안 뺐었다. 그런데 예측 근거(reason)가
# 이 파일에만 있고 predictions.csv 에는 없다(pipeline 이 reason_* 컬럼을 떼고
# 내보낸다). 그래서 화면의 "가격 변동 원인" 이 계속 비어 있었다. 발행기가 읽어야
# 하므로 올린다. 하루 200KB 면 1년에 75MB 로, 309GB 디스크에서는 무시할 수준이다.
PUBLISHED_FILES = {
    "predictions.csv",
    "predictions_api.json",
    "prediction_metadata.json",
    "validation_report.json",
}

# 이 일수보다 오래된 소매가를 기준으로 예측하면 경고한다. predict.py 와 같은 값.
STALE_REFERENCE_PRICE_DAYS = 14


def load_predict_pipeline():
    """예측기를 늦게 import 한다.

    DAG 파싱 때 catboost 를 끌어오면 스케줄러가 매번 무거워진다. task 안에서만
    필요하므로 호출 시점에 가져온다.
    """
    try:
        from agri_forecast.pipeline import predict_pipeline
    except ModuleNotFoundError as error:
        raise RuntimeError(
            "예측기 모듈을 찾지 못했습니다. catboost_price_forecaster/src 가 "
            "컨테이너에 마운트되고 PYTHONPATH 에 들어 있는지 확인하세요."
        ) from error
    return predict_pipeline


def stale_reference_items(predictions):
    """기준가격이 오래된 품목을 추려낸다. 예측을 막지는 않고 보고만 한다."""
    if "reference_price_age_days" not in predictions.columns:
        return []
    stale = (
        predictions.loc[
            predictions["reference_price_age_days"] > STALE_REFERENCE_PRICE_DAYS,
            ["item_code", "reference_price_age_days"],
        ]
        .drop_duplicates("item_code")
        .sort_values("reference_price_age_days", ascending=False)
    )
    return [
        {"item_code": str(row.item_code), "age_days": int(row.reference_price_age_days)}
        for row in stale.itertuples(index=False)
    ]


def run_prediction(
    client,
    *,
    input_dir,
    model_dir,
    output_dir,
    hdfs_root,
    expected_base_date=None,
    dry_run=False,
    verify_upload=False,
):
    predict_pipeline = load_predict_pipeline()
    result = predict_pipeline(input_dir, model_dir, output_dir)

    base_date = str(result.metadata["latest_as_of_date"])
    if expected_base_date and base_date != expected_base_date:
        # 번들이 예상한 기준일과 추론 결과가 다르면 날짜가 하루 밀린 것이다.
        # 그대로 두면 엉뚱한 날짜로 적재되어 화면에 옛 예측이 올라간다.
        raise RuntimeError(
            f"예측 기준일이 번들 예상과 다릅니다: 예상 {expected_base_date}, "
            f"실제 {base_date}. 선행 Gold DAG 가 늦었는지 확인하세요."
        )

    destination = f"{hdfs_root}/gold/predictions/base_date={base_date}"
    manifest = publish_path(
        output_dir,
        destination,
        client=client,
        hdfs_root=hdfs_root,
        include_names=PUBLISHED_FILES,
        dry_run=dry_run,
        verify_upload=verify_upload,
    )

    return {
        "schema_version": "price_prediction_run_v1",
        "created_at": now_seoul_iso(),
        "base_date": base_date,
        "destination": destination,
        "dry_run": bool(dry_run),
        "prediction_rows": int(result.metadata["prediction_rows"]),
        "item_count": int(result.metadata["item_count"]),
        "uploaded_file_count": int(manifest["file_count"]),
        "uploaded_bytes": int(manifest["total_bytes"]),
        "input_validation_warnings": list(result.validation.get("warnings") or []),
        "stale_reference_items": stale_reference_items(result.predictions),
    }


def parse_args(argv=None):
    settings = hdfs_settings_from_env()
    parser = argparse.ArgumentParser(description="CatBoost 가격 예측 실행 및 HDFS 적재")
    parser.add_argument("--input-dir", required=True, help="입력 번들 폴더")
    parser.add_argument(
        "--model-dir",
        default="/opt/airflow/models",
        help="catboost_model.cbm 과 model_config.json 이 있는 폴더",
    )
    parser.add_argument("--output-dir", required=True, help="예측 산출물을 쓸 폴더")
    parser.add_argument("--hdfs-root", default=settings["hdfs_root"])
    parser.add_argument("--hdfs-web-url", default=settings["base_url"])
    parser.add_argument("--hdfs-user", default=settings["user"])
    parser.add_argument(
        "--expected-base-date",
        help="번들이 계산한 기준일(YYYY-MM-DD). 추론 결과와 다르면 실패시킨다",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="추론은 하되 HDFS 에 올리지 않는다",
    )
    parser.add_argument(
        "--verify-upload",
        action="store_true",
        help="업로드 직후 HDFS 에서 다시 읽어 SHA-256 을 비교한다",
    )
    parser.add_argument("--status-report", help="실행 상태보고서 JSON 경로")
    return parser.parse_args(argv)


def main(argv=None):
    configure_utf8_stdio()
    args = parse_args(argv)
    client = WebHdfsClient(args.hdfs_web_url, user=args.hdfs_user)
    report = run_prediction(
        client,
        input_dir=args.input_dir,
        model_dir=args.model_dir,
        output_dir=args.output_dir,
        hdfs_root=args.hdfs_root.rstrip("/"),
        expected_base_date=args.expected_base_date,
        dry_run=args.dry_run,
        verify_upload=args.verify_upload,
    )
    if args.status_report:
        write_json(Path(args.status_report), report)

    action = "검증만 했습니다(dry-run)" if report["dry_run"] else "적재했습니다"
    print(f"예측 {report['prediction_rows']:,}행 / 품목 {report['item_count']}종 {action}")
    print("기준일: " + report["base_date"])
    print("목적지: " + report["destination"])
    for warning in report["input_validation_warnings"]:
        print("입력 경고: " + str(warning), file=sys.stderr)
    for item in report["stale_reference_items"]:
        print(
            f"기준가격 경고: {item['item_code']} {item['age_days']}일 전 가격 사용",
            file=sys.stderr,
        )
    return report


if __name__ == "__main__":
    main()
