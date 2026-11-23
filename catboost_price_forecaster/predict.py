"""저장된 CatBoost 모델로 최신 D+1~D+7 가격을 예측합니다."""

from __future__ import annotations

import os
from pathlib import Path
import sys


sys.dont_write_bytecode = True
PROJECT_DIR = Path(__file__).resolve().parent
EXPECTED_VENV = (PROJECT_DIR / ".venv").resolve()
ACTIVE_VENV = os.environ.get("VIRTUAL_ENV")
if not ACTIVE_VENV or Path(ACTIVE_VENV).resolve() != EXPECTED_VENV:
    raise SystemExit(
        "가상환경을 먼저 활성화하세요.\n"
        "PowerShell: .\\.venv\\Scripts\\Activate.ps1\n"
        "Git Bash:   source .venv/Scripts/activate\n"
        "활성화 후:  python predict.py"
    )

SOURCE_DIR = PROJECT_DIR / "src"
if str(SOURCE_DIR) not in sys.path:
    sys.path.insert(0, str(SOURCE_DIR))

try:
    from agri_forecast.pipeline import PredictionPipelineResult, predict_pipeline
except ModuleNotFoundError as exc:
    raise ModuleNotFoundError(
        f"필수 Python 모듈 '{exc.name}'을(를) 찾지 못했습니다. SETUP.bat을 실행하세요."
    ) from exc


INPUT_DIR = PROJECT_DIR / "data" / "input"
MODEL_DIR = PROJECT_DIR / "outputs" / "model"
OUTPUT_DIR = PROJECT_DIR / "outputs" / "predictions"
STALE_REFERENCE_PRICE_DAYS = 14  # 이 일수보다 오래된 가격을 기준으로 예측하면 경고합니다.


def run() -> PredictionPipelineResult:
    print("[1/2] 저장된 CatBoost 모델과 최신 CSV 불러오기")
    print("[2/2] 최신 D+1~D+7 예측 결과 생성")
    result = predict_pipeline(INPUT_DIR, MODEL_DIR, OUTPUT_DIR)
    columns = [
        "item_name",
        "horizon",
        "forecast_type",
        "forecast_valid_date",
        "reference_retail_price_won_per_kg",
        "reference_price_age_days",
        "predicted_retail_price_won_per_kg",
    ]
    print(f"\n예측 기준일: {result.metadata['latest_as_of_date']}")
    print(f"예측 품목: {result.metadata['item_count']:,}개 / 결과 {result.metadata['prediction_rows']:,}행")
    print(f"품목별 이유: {result.metadata['reason_count']:,}개 (단기 D+1~D+3 / 중기 D+4~D+7)")
    print(result.predictions[columns].to_string(index=False))
    print(f"\nCSV 결과: {(result.output_dir / 'predictions.csv').resolve()}")
    print(f"API용 JSON: {(result.output_dir / 'predictions_api.json').resolve()}")
    if result.validation["warnings"]:
        print("\n데이터 경고")
        for warning in result.validation["warnings"]:
            print(f"- {warning}")
    stale = (
        result.predictions.loc[
            result.predictions["reference_price_age_days"].gt(STALE_REFERENCE_PRICE_DAYS),
            ["item_code", "item_name", "reference_price_age_days"],
        ]
        .drop_duplicates("item_code")
        .sort_values("reference_price_age_days", ascending=False)
    )
    if not stale.empty:
        print(f"\n기준가격 경고 ({STALE_REFERENCE_PRICE_DAYS}일 초과)")
        for row in stale.itertuples(index=False):
            print(f"- {row.item_name} ({row.item_code}): {int(row.reference_price_age_days)}일 전 가격 사용")
    return result


if __name__ == "__main__":
    run()
