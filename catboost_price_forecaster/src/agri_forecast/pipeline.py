from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from .features import build_feature_sets
from .explanations import build_item_reason
from .modeling import predict_with_model, train_model
from .validation import load_tables, validate_tables


@dataclass
class TrainingPipelineResult:
    model_dir: Path
    metrics: dict
    validation: dict
    metadata: dict


@dataclass
class PredictionPipelineResult:
    output_dir: Path
    predictions: pd.DataFrame
    validation: dict
    metadata: dict


def validate_training_end_date(actual: str, expected: str | None) -> None:
    if expected is not None and actual != expected:
        raise ValueError(
            "학습 타깃 종료일이 설정과 다릅니다. "
            f"설정={expected}, 실제={actual}. "
            "data/input의 날짜 범위를 확인하세요."
        )


def _json_default(value):
    if hasattr(value, "item"):
        return value.item()
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    raise TypeError(f"JSON으로 변환할 수 없습니다: {type(value)!r}")


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=_json_default), encoding="utf-8")


def _validate_prediction_horizons(predictions: pd.DataFrame) -> None:
    expected_horizons = set(range(1, 8))
    problems: list[str] = []
    flat_price_items: list[str] = []
    for (item_code, item_name), group in predictions.groupby(["item_code", "item_name"], sort=True):
        horizons = group["horizon"].astype(int)
        actual_horizons = set(horizons)
        if len(group) != 7 or not horizons.is_unique or actual_horizons != expected_horizons:
            problems.append(
                f"{item_name}({item_code}): 행={len(group)}, Horizon={sorted(actual_horizons)}"
            )
        # 서비스 가격은 소수 둘째 자리로 반올림한다. 서로 다른 원시 예측도 차이가
        # 0.01원보다 작으면 일부 Horizon이 같은 값으로 표시될 수 있으므로, 일부
        # 중복만으로 정상 배치를 막지 않는다. 대신 7일 전체가 한 값으로 붕괴한
        # 경우는 Horizon 효과가 사라진 것으로 보고 계속 차단한다.
        if group["predicted_retail_price_won_per_kg"].nunique(dropna=False) == 1:
            flat_price_items.append(f"{item_name}({item_code})")

    if problems:
        raise ValueError(
            "품목별 예측은 D+1~D+7이 각각 한 번씩 있어야 합니다: " + "; ".join(problems)
        )
    if flat_price_items:
        raise ValueError(
            "D+1~D+7 예측가격이 모두 같은 품목이 있습니다. 모델과 Horizon 피처를 확인하세요: "
            + ", ".join(flat_price_items)
        )


def _build_api_predictions(predictions: pd.DataFrame) -> list[dict[str, Any]]:
    api_items: list[dict[str, Any]] = []
    ordered = predictions.sort_values(["item_code", "horizon"])
    for (item_code, item_name), group in ordered.groupby(["item_code", "item_name"], sort=True):
        first = group.iloc[0]
        reason = build_item_reason(group)
        confidence = (
            None if pd.isna(first.get("confidence")) else float(first["confidence"])
        )
        validation_wape = (
            None
            if pd.isna(first.get("validation_wape_percent"))
            else float(first["validation_wape_percent"])
        )
        api_items.append(
            {
                "itemCode": str(item_code),
                "itemName": str(item_name),
                "modelVersion": str(first["model_version"]),
                "asOfDate": pd.Timestamp(first["as_of_date"]).date().isoformat(),
                "referencePrice": float(first["reference_retail_price_won_per_kg"]),
                "referencePriceAgeDays": int(first["reference_price_age_days"]),
                "confidence": confidence,
                "trainingDataStartDate": first.get("training_data_start_date"),
                "trainingDataEndDate": first.get("training_data_end_date"),
                "modelUpdatedAt": first.get("model_updated_at"),
                "accuracy": {
                    "metric": first.get("accuracy_metric"),
                    "basis": first.get("accuracy_basis"),
                    "validationWapePercent": validation_wape,
                    "predictionAccuracyPercent": confidence,
                },
                "dailyForecasts": [
                    {
                        "horizon": int(row.horizon),
                        "targetDate": pd.Timestamp(row.forecast_valid_date).date().isoformat(),
                        "forecastType": str(row.forecast_type),
                        "predictedPrice": float(row.predicted_retail_price_won_per_kg),
                        "predictionIntervalLow": float(row.prediction_interval_low),
                        "predictionIntervalHigh": float(row.prediction_interval_high),
                    }
                    for row in group.itertuples(index=False)
                ],
                "reason": reason,
            }
        )
    return api_items


def train_pipeline(
    input_dir: str | Path,
    model_dir: str | Path,
    *,
    model_version: str,
    expected_training_data_end_date: str | None = None,
    iterations: int = 400,
    random_seed: int = 42,
    learning_rate: float = 0.05,
    depth: int = 7,
    l2_leaf_reg: float = 5.0,
    random_strength: float = 0.5,
    border_count: int = 128,
    extreme_rain_feature_weight: float = 1.0,
    task_type: str = "CPU",
    devices: str | None = None,
) -> TrainingPipelineResult:
    model_version = str(model_version).strip()
    if not model_version:
        raise ValueError("model_version은 비워둘 수 없습니다.")

    output = Path(model_dir)
    output.mkdir(parents=True, exist_ok=True)
    tables, files = load_tables(input_dir)
    validation = validate_tables(tables)
    feature_sets = build_feature_sets(tables)
    training_data_start_date = (
        pd.Timestamp(feature_sets.training["forecast_valid_date"].min()).date().isoformat()
    )
    training_data_end_date = (
        pd.Timestamp(feature_sets.training["forecast_valid_date"].max()).date().isoformat()
    )
    validate_training_end_date(training_data_end_date, expected_training_data_end_date)
    training_result = train_model(
        feature_sets.training,
        output / "catboost_model.cbm",
        iterations=iterations,
        random_seed=random_seed,
        learning_rate=learning_rate,
        depth=depth,
        l2_leaf_reg=l2_leaf_reg,
        random_strength=random_strength,
        border_count=border_count,
        extreme_rain_feature_weight=extreme_rain_feature_weight,
        task_type=task_type,
        devices=devices,
    )
    training_result.model_config["model_version"] = model_version
    model_updated_at = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
    training_result.model_config.update(
        {
            "training_data_start_date": training_data_start_date,
            "training_data_end_date": training_data_end_date,
            "model_updated_at": model_updated_at,
        }
    )
    metadata = {
        **feature_sets.metadata,
        "model_version": model_version,
        "training_rows": training_result.model_config["training_rows"],
        "input_files": files,
        "iterations_requested": iterations,
        "random_seed": random_seed,
        "learning_rate": learning_rate,
        "depth": depth,
        "l2_leaf_reg": l2_leaf_reg,
        "random_strength": random_strength,
        "border_count": border_count,
        "extreme_rain_feature_weight": extreme_rain_feature_weight,
        "task_type": task_type,
        "devices": devices,
        "feature_count": len(training_result.model_config["feature_columns"]),
        "item_count": len(training_result.model_config["trained_item_codes"]),
        "item_codes": training_result.model_config["trained_item_codes"],
        "training_data_start_date": training_data_start_date,
        "training_data_end_date": training_data_end_date,
        "model_updated_at": model_updated_at,
        "accuracy_metric": training_result.model_config["accuracy_metric"],
        "accuracy_basis": training_result.model_config["accuracy_basis"],
    }
    training_result.feature_importance.to_csv(
        output / "feature_importance.csv", index=False, encoding="utf-8-sig"
    )
    _write_json(output / "metrics.json", training_result.metrics)
    _write_json(output / "model_config.json", training_result.model_config)
    _write_json(output / "training_metadata.json", metadata)
    _write_json(output / "validation_report.json", validation)
    return TrainingPipelineResult(output, training_result.metrics, validation, metadata)


def predict_pipeline(
    input_dir: str | Path,
    model_dir: str | Path,
    output_dir: str | Path,
) -> PredictionPipelineResult:
    model_root = Path(model_dir)
    config_path = model_root / "model_config.json"
    if not config_path.is_file():
        raise FileNotFoundError(f"모델 설정이 없습니다: {config_path}. 먼저 train.py를 실행하세요.")

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    tables, files = load_tables(input_dir)
    validation = validate_tables(tables)
    feature_sets = build_feature_sets(tables)
    model_config = json.loads(config_path.read_text(encoding="utf-8"))
    model_version = str(model_config.get("model_version", "")).strip()
    if not model_version:
        raise ValueError(
            "모델 버전이 없습니다. train.py의 MODEL_VERSION을 설정하고 다시 학습하세요."
        )
    predictions = predict_with_model(
        feature_sets.latest,
        model_root / "catboost_model.cbm",
        model_config,
    )
    # 기준가가 없어 예측에서 빠진 품목. 배치는 계속 돌지만 그 품목은 그날 예측이
    # 없으므로, 메타데이터와 검증 리포트 양쪽에 남겨 운영에서 놓치지 않게 한다.
    skipped_items = [str(code) for code in (predictions.attrs.get("baseline_skipped_items") or [])]
    if skipped_items:
        validation = {
            **validation,
            "warnings": [
                *(validation.get("warnings") or []),
                f"기준 소매가가 없어 예측에서 제외된 품목 {len(skipped_items)}종: "
                f"{', '.join(skipped_items)}",
            ],
        }
    predictions["model_version"] = model_version
    _validate_prediction_horizons(predictions)
    api_predictions = _build_api_predictions(predictions)
    metadata = {
        "model_version": model_version,
        "latest_as_of_date": feature_sets.metadata["latest_as_of_date"],
        "prediction_rows": int(len(predictions)),
        "item_count": int(predictions["item_code"].nunique()),
        "reason_count": len(api_predictions),
        "item_codes": sorted(predictions["item_code"].astype(str).unique()),
        "baseline_skipped_item_codes": skipped_items,
        "model_training_rows": int(model_config["training_rows"]),
        "training_data_start_date": model_config.get("training_data_start_date"),
        "training_data_end_date": model_config.get("training_data_end_date"),
        "model_updated_at": model_config.get("model_updated_at"),
        "accuracy_metric": model_config.get("accuracy_metric"),
        "accuracy_basis": model_config.get("accuracy_basis"),
        "input_files": files,
    }
    internal_reason_columns = [column for column in predictions if column.startswith("reason_")]
    internal_reason_columns.append("predicted_change_percent")
    exported_predictions = predictions.drop(columns=internal_reason_columns)
    exported_predictions.to_csv(output / "predictions.csv", index=False, encoding="utf-8-sig")
    _write_json(output / "predictions_api.json", api_predictions)
    _write_json(output / "prediction_metadata.json", metadata)
    _write_json(output / "validation_report.json", validation)
    return PredictionPipelineResult(output, exported_predictions, validation, metadata)
