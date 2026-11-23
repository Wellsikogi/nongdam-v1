"""CSV로 CatBoost 모델을 학습하고 모델 파일을 저장합니다."""

from __future__ import annotations

import os
from pathlib import Path
import sys
from threading import Event, Thread
from time import monotonic


sys.dont_write_bytecode = True
PROJECT_DIR = Path(__file__).resolve().parent
EXPECTED_VENV = (PROJECT_DIR / ".venv").resolve()
ACTIVE_VENV = os.environ.get("VIRTUAL_ENV")
if not ACTIVE_VENV or Path(ACTIVE_VENV).resolve() != EXPECTED_VENV:
    raise SystemExit(
        "가상환경을 먼저 활성화하세요.\n"
        "PowerShell: .\\.venv\\Scripts\\Activate.ps1\n"
        "Git Bash:   source .venv/Scripts/activate\n"
        "활성화 후:  python train.py"
    )

SOURCE_DIR = PROJECT_DIR / "src"
if str(SOURCE_DIR) not in sys.path:
    sys.path.insert(0, str(SOURCE_DIR))

try:
    from agri_forecast.pipeline import TrainingPipelineResult, train_pipeline
    from catboost.utils import get_gpu_device_count
except ModuleNotFoundError as exc:
    raise ModuleNotFoundError(
        f"필수 Python 모듈 '{exc.name}'을(를) 찾지 못했습니다. SETUP.bat을 실행하세요."
    ) from exc


INPUT_DIR = PROJECT_DIR / "data" / "input"
MODEL_DIR = PROJECT_DIR / "outputs" / "model"
# 학습 설정: 아래 값만 수정하면 됩니다.
MODEL_VERSION = "catboost-20260923-v1"  # 운영에서 모델을 구분하는 고유 버전: 재학습 배포 때마다 변경합니다.
TRAINING_DATA_END_DATE = "2026-08-31"  # 이 날짜 이후의 실제가격은 이번 모델 학습 타깃에 포함하지 않습니다.
ITERATIONS = 400  # 검토할 최대 트리 수: 이 범위에서 품목 평균 WAPE가 가장 낮은 지점을 선택합니다.
LEARNING_RATE = 0.05  # 한 번에 학습하는 정도: 작으면 안정적이지만 더 많은 iteration이 필요합니다.
DEPTH = 7  # 트리 깊이: 크면 복잡한 관계를 학습하지만 느려지고 과적합 위험이 커집니다.
L2_LEAF_REG = 5.0  # 과적합을 줄이는 규제 강도: 클수록 모델을 단순하게 만듭니다.
RANDOM_STRENGTH = 0.5  # 트리 생성에 넣는 무작위성: 높이면 과적합을 줄일 수 있지만 결과 변동이 커집니다.
BORDER_COUNT = 128  # 숫자 데이터를 나누는 구간 수: 크면 정밀해지지만 GPU 메모리와 시간이 늘어납니다.
EXTREME_RAIN_FEATURE_WEIGHT = 5.0  # 폭우 파생 피처의 분할 우선도: 1은 일반 피처와 동일하며 클수록 먼저 검토합니다.
RANDOM_SEED = 42  # 무작위 기준값: 같은 조건의 학습 결과를 최대한 비슷하게 재현할 때 사용합니다.
TASK_TYPE = "GPU"  # 학습 장치: "GPU"는 빠르고 "CPU"는 현재 데이터에서 정확도가 조금 더 좋았습니다.
GPU_DEVICES = "0"  # 사용할 GPU 번호: GPU가 한 개면 "0"을 그대로 사용합니다.


def _show_elapsed_time(stop_event: Event, started_at: float) -> None:
    while not stop_event.wait(15):
        elapsed = int(monotonic() - started_at)
        minutes, seconds = divmod(elapsed, 60)
        print(f"[진행 중] 총 경과시간 {minutes}분 {seconds:02d}초", flush=True)


def _print_item_metrics(metrics: dict) -> None:
    print("\n품목별 검증 결과")
    for item_code, item_metrics in metrics.get("by_item", {}).items():
        item_name = item_metrics.get("item_name", item_code)
        label = f"{item_name} ({item_code})" if item_name != item_code else item_code
        print(
            f"- {label}: MAE {item_metrics['mae']:,.2f} 원/kg, "
            f"WAPE {item_metrics['wape_percent']:.2f}%, "
            f"예측 정확도 {item_metrics['prediction_accuracy_percent']:.2f}% "
            f"(검증 {item_metrics['rows']:,}행)"
        )


def _macro_item_wape(metrics: dict) -> float:
    stored = metrics.get("overall", {}).get("macro_item_wape_percent")
    if stored is not None:
        return float(stored)
    item_wapes = [item["wape_percent"] for item in metrics.get("by_item", {}).values()]
    return sum(item_wapes) / len(item_wapes) if item_wapes else float("nan")


def _print_event_metrics(metrics: dict) -> None:
    baseline = metrics["latest_price_baseline"]
    print("\n최근 가격 기준 모델 비교")
    print(
        f"- 최근 가격 그대로: 통합 WAPE {baseline['wape_percent']:.2f}%, "
        f"품목 평균 WAPE {baseline['macro_item_wape_percent']:.2f}%"
    )
    print(
        f"- CatBoost: 통합 WAPE {metrics['overall']['wape_percent']:.2f}%, "
        f"품목 평균 WAPE {_macro_item_wape(metrics):.2f}%"
    )

    events = metrics["event_evaluation"]
    print("\n강수량 구간별 검증")
    for threshold, comparison in events["heavy_rain_mm"].items():
        model = comparison["model"]
        baseline = comparison["latest_price_baseline"]
        if not model["rows"]:
            print(f"- {threshold}mm 이상: 검증 행 없음")
            continue
        print(
            f"- {threshold}mm 이상 {model['rows']:,}행: "
            f"CatBoost 품목 평균 WAPE {model['macro_item_wape_percent']:.2f}%, "
            f"최근 가격 {baseline['macro_item_wape_percent']:.2f}%"
        )

    print("\n실제 가격 급변 구간 검증")
    for threshold, comparison in events["actual_price_change_percent"].items():
        model = comparison["model"]
        baseline = comparison["latest_price_baseline"]
        if not model["rows"]:
            print(f"- {threshold}% 이상 변화: 검증 행 없음")
            continue
        print(
            f"- {threshold}% 이상 변화 {model['rows']:,}행: "
            f"CatBoost 품목 평균 WAPE {model['macro_item_wape_percent']:.2f}%, "
            f"최근 가격 {baseline['macro_item_wape_percent']:.2f}%"
        )

    normal = events["short_term_normal_rain_below_50mm"]["model"]
    heavy = events["heavy_rain_mm"]["50"]["model"]
    if heavy["rows"]:
        print("\n50mm 기준 평상시·폭우 품목별 WAPE")
        for item_code, heavy_metrics in heavy["by_item"].items():
            normal_metrics = normal["by_item"].get(item_code)
            normal_text = (
                f"평상시 {normal_metrics['wape_percent']:.2f}% ({normal_metrics['rows']:,}행), "
                if normal_metrics
                else "평상시 검증 행 없음, "
            )
            print(
                f"- {heavy_metrics['item_name']} ({item_code}): {normal_text}"
                f"폭우 {heavy_metrics['wape_percent']:.2f}% ({heavy_metrics['rows']:,}행)"
            )


def run() -> TrainingPipelineResult:
    if TASK_TYPE == "GPU" and get_gpu_device_count() < 1:
        raise RuntimeError(
            "CatBoost가 NVIDIA GPU를 찾지 못했습니다. NVIDIA 드라이버를 확인하거나 "
            "train.py의 TASK_TYPE을 'CPU'로 변경하세요."
        )
    started_at = monotonic()
    stop_event = Event()
    timer = Thread(target=_show_elapsed_time, args=(stop_event, started_at), daemon=True)
    timer.start()
    print("[1/2] CSV 검증 및 학습 피처 생성", flush=True)
    device_label = f"GPU {GPU_DEVICES}번" if TASK_TYPE == "GPU" else "CPU"
    print(f"[2/2] CatBoost 모델 학습 및 저장 - {device_label} 사용", flush=True)
    print(
        "학습 설정: "
        f"iterations={ITERATIONS}, learning_rate={LEARNING_RATE}, depth={DEPTH}, "
        f"border_count={BORDER_COUNT}",
        flush=True,
    )
    try:
        result = train_pipeline(
            INPUT_DIR,
            MODEL_DIR,
            model_version=MODEL_VERSION,
            expected_training_data_end_date=TRAINING_DATA_END_DATE,
            iterations=ITERATIONS,
            random_seed=RANDOM_SEED,
            learning_rate=LEARNING_RATE,
            depth=DEPTH,
            l2_leaf_reg=L2_LEAF_REG,
            random_strength=RANDOM_STRENGTH,
            border_count=BORDER_COUNT,
            extreme_rain_feature_weight=EXTREME_RAIN_FEATURE_WEIGHT,
            task_type=TASK_TYPE,
            devices=GPU_DEVICES,
        )
    finally:
        stop_event.set()
        timer.join()
    elapsed = int(monotonic() - started_at)
    minutes, seconds = divmod(elapsed, 60)
    print("\n학습 완료")
    print(f"총 소요시간: {minutes}분 {seconds:02d}초")
    print(f"학습 품목: {result.metadata['item_count']:,}개")
    print(f"모델 버전: {result.metadata['model_version']}")
    print(f"학습 행: {result.metadata['training_rows']:,}")
    print(f"입력 피처: {result.metadata['feature_count']:,}개")
    print(f"검증 MAE: {result.metrics['overall']['mae']:,.2f} 원/kg")
    print(f"검증 통합 WAPE: {result.metrics['overall']['wape_percent']:.2f}%")
    print(f"검증 품목 평균 WAPE: {_macro_item_wape(result.metrics):.2f}%")
    print(
        "검증 품목 평균 예측 정확도(100-WAPE): "
        f"{result.metrics['overall']['macro_item_prediction_accuracy_percent']:.2f}%"
    )
    _print_item_metrics(result.metrics)
    _print_event_metrics(result.metrics)
    print(f"모델 파일: {(result.model_dir / 'catboost_model.cbm').resolve()}")
    if result.validation["warnings"]:
        print("\n데이터 경고")
        for warning in result.validation["warnings"]:
            print(f"- {warning}")
    return result


if __name__ == "__main__":
    run()
