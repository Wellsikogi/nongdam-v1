from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from catboost import CatBoostRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error

from .explanations import build_prediction_reasons, reason_to_json


IDENTIFIER_COLUMNS = {
    "as_of_date",
    "forecast_valid_date",
    "forecast_issued_at",
    "shipment_available_at",
    "shipment_month",
    "item_name",
    "forecast_type",
    "target_price",
}


@dataclass
class TrainingResult:
    metrics: dict
    feature_importance: pd.DataFrame
    model_config: dict


def time_split_masks(frame: pd.DataFrame, validation_start: pd.Timestamp) -> tuple[pd.Series, pd.Series]:
    """검증 시작 이후의 타깃이 학습에 들어가지 않도록 경계 구간을 제거한다."""
    train = frame["as_of_date"].lt(validation_start) & frame["forecast_valid_date"].lt(validation_start)
    valid = frame["as_of_date"].ge(validation_start)
    return train, valid


def _metric_block(actual: np.ndarray, predicted: np.ndarray) -> dict[str, float | int]:
    error = actual - predicted
    denominator = float(np.abs(actual).sum())
    nonzero = actual != 0
    return {
        "rows": int(len(actual)),
        "mae": float(mean_absolute_error(actual, predicted)),
        "rmse": float(np.sqrt(mean_squared_error(actual, predicted))),
        "wape_percent": float(np.abs(error).sum() / denominator * 100) if denominator else float("nan"),
        "mape_percent": float(np.mean(np.abs(error[nonzero] / actual[nonzero])) * 100) if nonzero.any() else float("nan"),
    }


def prediction_accuracy_percent(wape_percent: float) -> float:
    """WAPE를 화면용 예측 정확도로 환산한다.

    통계적 신뢰확률이 아니라 `100 - WAPE(%)`이며, 백엔드 confidence의
    허용 범위에 맞게 0~100으로 제한한다.
    """
    value = float(wape_percent)
    if not np.isfinite(value):
        raise ValueError(f"WAPE가 유효한 숫자가 아닙니다: {wape_percent!r}")
    return float(np.clip(100.0 - value, 0.0, 100.0))


def _macro_item_wape(actual: np.ndarray, predicted: np.ndarray, item_codes: np.ndarray) -> float:
    item_scores: list[float] = []
    for item_code in np.unique(item_codes):
        mask = item_codes == item_code
        denominator = float(np.abs(actual[mask]).sum())
        if denominator:
            item_scores.append(float(np.abs(actual[mask] - predicted[mask]).sum() / denominator * 100))
    return float(np.mean(item_scores)) if item_scores else float("nan")


def _prediction_metrics(frame: pd.DataFrame, prediction_column: str) -> dict:
    """선택된 검증 행의 전체·품목별 오차를 같은 방식으로 계산합니다."""
    if frame.empty:
        return {"rows": 0, "by_item": {}}
    actual = frame["target_price"].to_numpy(dtype=float)
    predicted = frame[prediction_column].to_numpy(dtype=float)
    item_codes = frame["item_code"].astype(str).to_numpy()
    result = _metric_block(actual, predicted)
    result["macro_item_wape_percent"] = _macro_item_wape(actual, predicted, item_codes)
    result["by_item"] = {}
    for item_code, group in frame.groupby("item_code"):
        item_result = _metric_block(
            group["target_price"].to_numpy(dtype=float),
            group[prediction_column].to_numpy(dtype=float),
        )
        item_result["item_name"] = str(group["item_name"].iloc[0])
        result["by_item"][str(item_code)] = item_result
    return result


def _prepare(frame: pd.DataFrame, feature_columns: list[str], categorical: list[str]) -> pd.DataFrame:
    result = frame.reindex(columns=feature_columns).copy()
    result = result.replace([np.inf, -np.inf], np.nan)
    for column in categorical:
        result[column] = result[column].fillna("__MISSING__").astype(str)
    for column in set(feature_columns) - set(categorical):
        result[column] = pd.to_numeric(result[column], errors="coerce")
    return result


def _item_horizon_offsets(frame: pd.DataFrame, log_ratio: np.ndarray) -> dict[str, float]:
    """학습 구간의 품목·Horizon별 평균 가격 변화율을 계산한다."""
    values = frame[["item_code", "horizon"]].copy()
    values["log_ratio"] = log_ratio
    grouped = values.groupby(["item_code", "horizon"])["log_ratio"].mean()
    return {f"{item}|{int(horizon)}": float(value) for (item, horizon), value in grouped.items()}


def _offset_array(frame: pd.DataFrame, offsets: dict[str, float]) -> np.ndarray:
    """각 행에 해당하는 품목·Horizon 평균 변화율을 반환한다."""
    return np.array(
        [
            offsets.get(f"{item}|{int(horizon)}", 0.0)
            for item, horizon in zip(frame["item_code"], frame["horizon"])
        ],
        dtype=float,
    )


def train_model(
    training: pd.DataFrame,
    model_path: str | Path,
    *,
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
) -> TrainingResult:
    if len(training) < 200:
        raise ValueError(f"학습 가능한 행이 너무 적습니다: {len(training)}행")
    unique_dates = np.array(sorted(training["as_of_date"].dropna().unique()))
    if len(unique_dates) < 30:
        raise ValueError(f"학습 가능한 기준일이 너무 적습니다: {len(unique_dates)}일")
    split_index = max(1, min(len(unique_dates) - 1, int(len(unique_dates) * 0.8)))
    cutoff = pd.Timestamp(unique_dates[split_index])
    train_mask, valid_mask = time_split_masks(training, cutoff)
    purged_boundary_rows = int((~train_mask & ~valid_mask).sum())

    baseline = pd.to_numeric(training["retail_latest_available"], errors="coerce")
    usable_baseline = baseline.notna() & baseline.gt(0)
    excluded_missing_baseline_rows = int((~usable_baseline).sum())
    train_mask &= usable_baseline
    valid_mask &= usable_baseline

    feature_columns = [column for column in training.columns if column not in IDENTIFIER_COLUMNS]
    categorical = [
        column
        for column in feature_columns
        if column
        in {
            "item_code",
            "horizon_category",
            "issue_hour",
            "ship_status",
            "retail_status_lag1",
            "wholesale_status_lag1",
        }
        or training[column].dtype == "object"
    ]
    X_train = _prepare(training.loc[train_mask], feature_columns, categorical)
    X_valid = _prepare(training.loc[valid_mask], feature_columns, categorical)
    train_baseline = baseline.loc[train_mask].to_numpy(dtype=float)
    valid_baseline = baseline.loc[valid_mask].to_numpy(dtype=float)
    train_log_ratio = np.log(
        training.loc[train_mask, "target_price"].to_numpy(dtype=float) / train_baseline
    )
    y_valid_raw = training.loc[valid_mask, "target_price"].to_numpy(dtype=float)
    item_horizon_offsets = _item_horizon_offsets(training.loc[train_mask], train_log_ratio)
    train_offsets = _offset_array(training.loc[train_mask], item_horizon_offsets)
    valid_offsets = _offset_array(training.loc[valid_mask], item_horizon_offsets)
    y_train = train_log_ratio - train_offsets
    y_valid = np.log(y_valid_raw / valid_baseline) - valid_offsets

    base_params = {
        "iterations": iterations,
        "depth": depth,
        "learning_rate": learning_rate,
        "loss_function": "RMSE",
        "eval_metric": "MAE",
        "random_seed": random_seed,
        "l2_leaf_reg": l2_leaf_reg,
        "random_strength": random_strength,
        "border_count": border_count,
        "allow_writing_files": False,
        "verbose": False,
        "thread_count": -1,
        "task_type": task_type,
    }
    extreme_rain_features = [
        column
        for column in feature_columns
        if any(
            marker in column
            for marker in (
                "_max_production_region",
                "_shipment_share_ge_",
                "_weighted_excess_",
                "fc_rain_cumulative_",
                "fc_rain_recent7_",
            )
        )
    ]
    if extreme_rain_feature_weight != 1.0:
        extreme_rain_feature_set = set(extreme_rain_features)
        base_params["feature_weights"] = [
            extreme_rain_feature_weight if column in extreme_rain_feature_set else 1.0
            for column in feature_columns
        ]
    if task_type == "GPU" and devices is not None:
        base_params["devices"] = devices
    print("[CatBoost 1/2] 검증용 모델 학습 - remaining은 현재 단계의 예상 남은 시간입니다.", flush=True)
    candidate = CatBoostRegressor(**base_params)
    candidate.fit(
        X_train,
        y_train,
        cat_features=categorical,
        eval_set=(X_valid, y_valid),
        use_best_model=False,
        verbose=50,
    )
    valid_item_codes = training.loc[valid_mask, "item_code"].astype(str).to_numpy()
    best_iterations = 1
    best_macro_wape = float("inf")
    for current_iteration, log_prediction in enumerate(candidate.staged_predict(X_valid), start=1):
        raw_prediction = np.maximum(
            0.0, valid_baseline * np.exp(valid_offsets + log_prediction)
        )
        macro_wape = _macro_item_wape(y_valid_raw, raw_prediction, valid_item_codes)
        if macro_wape < best_macro_wape:
            best_macro_wape = macro_wape
            best_iterations = current_iteration
    print(
        f"[선택] 품목 평균 WAPE 최저 iteration={best_iterations}, WAPE={best_macro_wape:.4f}%",
        flush=True,
    )
    valid_prediction = np.maximum(
        0.0,
        valid_baseline
        * np.exp(valid_offsets + candidate.predict(X_valid, ntree_end=best_iterations)),
    )
    validation = training.loc[
        valid_mask,
        ["as_of_date", "forecast_valid_date", "item_code", "item_name", "horizon", "target_price"],
    ].copy()
    validation["predicted_price"] = valid_prediction
    validation["residual"] = validation["target_price"] - validation["predicted_price"]
    validation["latest_price_baseline"] = valid_baseline
    validation["max_forecast_rainfall"] = pd.to_numeric(
        training.loc[valid_mask, "fc_rain_max_production_region"], errors="coerce"
    ).to_numpy(dtype=float)
    validation["actual_price_change_percent"] = (
        np.abs(validation["target_price"].to_numpy(dtype=float) / valid_baseline - 1.0) * 100
    )

    metrics: dict = {
        "split": {
            "train_rows": int(train_mask.sum()),
            "validation_rows": int(valid_mask.sum()),
            "purged_boundary_rows": purged_boundary_rows,
            "excluded_missing_baseline_rows": excluded_missing_baseline_rows,
            "validation_start": cutoff.strftime("%Y-%m-%d"),
            "train_end": training.loc[train_mask, "as_of_date"].max().strftime("%Y-%m-%d"),
            "validation_end": training.loc[valid_mask, "as_of_date"].max().strftime("%Y-%m-%d"),
        },
        "best_iteration": best_iterations,
        "iteration_selection_metric": "macro_item_wape_percent",
        "overall": _metric_block(y_valid_raw, valid_prediction),
        "by_item": {},
        "by_horizon": {},
    }
    for item_code, group in validation.groupby("item_code"):
        item_metrics = _metric_block(
            group["target_price"].to_numpy(), group["predicted_price"].to_numpy()
        )
        item_metrics["item_name"] = str(group["item_name"].iloc[0])
        item_metrics["prediction_accuracy_percent"] = prediction_accuracy_percent(
            item_metrics["wape_percent"]
        )
        metrics["by_item"][str(item_code)] = item_metrics
    metrics["overall"]["macro_item_wape_percent"] = float(
        np.mean([item_metrics["wape_percent"] for item_metrics in metrics["by_item"].values()])
    )
    metrics["overall"]["prediction_accuracy_percent"] = prediction_accuracy_percent(
        metrics["overall"]["wape_percent"]
    )
    metrics["overall"]["macro_item_prediction_accuracy_percent"] = (
        prediction_accuracy_percent(metrics["overall"]["macro_item_wape_percent"])
    )
    for horizon, group in validation.groupby("horizon"):
        metrics["by_horizon"][str(int(horizon))] = _metric_block(
            group["target_price"].to_numpy(), group["predicted_price"].to_numpy()
        )
    metrics["latest_price_baseline"] = _prediction_metrics(validation, "latest_price_baseline")
    event_evaluation: dict = {"heavy_rain_mm": {}, "actual_price_change_percent": {}}
    for threshold in (30, 50, 80, 100):
        event_rows = validation.loc[validation["max_forecast_rainfall"].ge(threshold)]
        event_evaluation["heavy_rain_mm"][str(threshold)] = {
            "model": _prediction_metrics(event_rows, "predicted_price"),
            "latest_price_baseline": _prediction_metrics(event_rows, "latest_price_baseline"),
        }
    short_term_normal = validation.loc[
        validation["max_forecast_rainfall"].notna()
        & validation["max_forecast_rainfall"].lt(50)
    ]
    event_evaluation["short_term_normal_rain_below_50mm"] = {
        "model": _prediction_metrics(short_term_normal, "predicted_price"),
        "latest_price_baseline": _prediction_metrics(short_term_normal, "latest_price_baseline"),
    }
    for threshold in (5, 10):
        event_rows = validation.loc[validation["actual_price_change_percent"].ge(threshold)]
        event_evaluation["actual_price_change_percent"][str(threshold)] = {
            "model": _prediction_metrics(event_rows, "predicted_price"),
            "latest_price_baseline": _prediction_metrics(event_rows, "latest_price_baseline"),
        }
    metrics["event_evaluation"] = event_evaluation

    final_params = dict(base_params)
    final_params["iterations"] = best_iterations
    final_model = CatBoostRegressor(**final_params)
    X_all = _prepare(training, feature_columns, categorical)
    all_baseline = baseline.to_numpy(dtype=float)
    all_usable = np.isfinite(all_baseline) & (all_baseline > 0)
    all_log_ratio = np.log(
        training.loc[all_usable, "target_price"].to_numpy(dtype=float) / all_baseline[all_usable]
    )
    final_item_horizon_offsets = _item_horizon_offsets(
        training.loc[all_usable], all_log_ratio
    )
    all_offsets = _offset_array(training.loc[all_usable], final_item_horizon_offsets)
    print("[CatBoost 2/2] 전체 데이터로 최종 모델 학습 및 저장", flush=True)
    final_model.fit(
        X_all.loc[all_usable],
        all_log_ratio - all_offsets,
        cat_features=categorical,
        verbose=50,
    )
    model_path = Path(model_path)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    final_model.save_model(str(model_path))

    interval_map = {
        f"{item}|{int(horizon)}": float(group["residual"].abs().quantile(0.9))
        for (item, horizon), group in validation.groupby(["item_code", "horizon"])
        if len(group) >= 10
    }
    model_config = {
        "feature_columns": feature_columns,
        "categorical_columns": categorical,
        "global_interval_radius": float(validation["residual"].abs().quantile(0.9)),
        "interval_radius_by_item_horizon": interval_map,
        "training_rows": int(usable_baseline.sum()),
        "iterations_used": best_iterations,
        "random_seed": random_seed,
        "learning_rate": learning_rate,
        "depth": depth,
        "l2_leaf_reg": l2_leaf_reg,
        "random_strength": random_strength,
        "border_count": border_count,
        "extreme_rain_feature_weight": extreme_rain_feature_weight,
        "task_type": task_type,
        "devices": devices,
        "target_transform": "log_ratio",
        "target_baseline_column": "retail_latest_available",
        "log_ratio_offset_by_item_horizon": final_item_horizon_offsets,
        "trained_item_codes": sorted(training.loc[all_usable, "item_code"].astype(str).unique()),
        "accuracy_metric": "ONE_MINUS_WAPE",
        "accuracy_basis": "TRAIN_VALIDATION",
        "validation_wape_percent_by_item": {
            item_code: float(item_metrics["wape_percent"])
            for item_code, item_metrics in metrics["by_item"].items()
        },
        "prediction_accuracy_percent_by_item": {
            item_code: float(item_metrics["prediction_accuracy_percent"])
            for item_code, item_metrics in metrics["by_item"].items()
        },
    }
    importance = pd.DataFrame(
        {"feature": feature_columns, "importance": final_model.get_feature_importance()}
    ).sort_values("importance", ascending=False, ignore_index=True)
    return TrainingResult(metrics, importance, model_config)


def predict_with_model(latest: pd.DataFrame, model_path: str | Path, model_config: dict) -> pd.DataFrame:
    model_path = Path(model_path)
    if not model_path.is_file():
        raise FileNotFoundError(f"학습 모델이 없습니다: {model_path}. 먼저 train.py를 실행하세요.")

    feature_columns = list(model_config["feature_columns"])
    categorical = list(model_config["categorical_columns"])
    trained_items = set(map(str, model_config.get("trained_item_codes", [])))
    input_items = set(latest["item_code"].astype(str))
    if not trained_items:
        raise ValueError("모델에 학습 품목 정보가 없습니다. 새 입력 데이터로 train.py를 다시 실행하세요.")
    if input_items != trained_items:
        raise ValueError(
            "모델 학습 품목과 입력 품목이 다릅니다. train.py를 다시 실행하세요. "
            f"입력 누락={sorted(trained_items - input_items)}, 입력 추가={sorted(input_items - trained_items)}"
        )
    model = CatBoostRegressor()
    model.load_model(str(model_path))

    baseline_column = str(model_config.get("target_baseline_column", "retail_latest_available"))
    log_ratio = model_config.get("target_transform", "log1p") == "log_ratio"

    # log_ratio 모델은 기준가에 비율을 곱해 예측값을 만든다. 기준가가 비었거나 0 이하면
    # 그 행은 계산 자체가 성립하지 않는다. 예전에는 여기서 배치를 통째로 중단시켰는데,
    # 그러면 비제철이라 소매가를 한 번도 못 구한 품목(retail_price_status=
    # INSUFFICIENT_CITIES) 하나 때문에 나머지 품목의 예측까지 같이 사라진다.
    # 격자에 가격을 붙이는 일은 features._attach_price_features 가 맡으므로 여기까지
    # 오는 결측은 드물지만, 한 품목의 구멍이 전량 실패로 번지지 않게 남겨 둔다.
    skipped_items: list[str] = []
    if log_ratio:
        candidate_baseline = pd.to_numeric(
            latest[baseline_column], errors="coerce"
        ).to_numpy(dtype=float)
        usable = np.isfinite(candidate_baseline) & (candidate_baseline > 0)
        if not usable.any():
            raise ValueError(
                f"예측 기준가격 '{baseline_column}'이 모든 품목에서 결측이거나 0 이하입니다."
            )
        if not usable.all():
            skipped_items = sorted(set(latest.loc[~usable, "item_code"].astype(str)))
            latest = latest.loc[usable].reset_index(drop=True)

    X_latest = _prepare(latest, feature_columns, categorical)
    model_prediction = model.predict(X_latest)
    prediction_baseline = pd.to_numeric(
        latest[baseline_column], errors="coerce"
    ).to_numpy(dtype=float)
    if log_ratio:
        offsets = model_config.get("log_ratio_offset_by_item_horizon", {})
        prediction_offsets = _offset_array(latest, offsets)
        latest_prediction = prediction_baseline * np.exp(prediction_offsets + model_prediction)
    else:
        latest_prediction = np.expm1(model_prediction)
    latest_prediction = np.maximum(0.0, latest_prediction)

    predictions = latest[
        [
            "as_of_date",
            "forecast_issued_at",
            "forecast_valid_date",
            "item_code",
            "item_name",
            "horizon",
            "forecast_type",
        ]
    ].copy()
    predictions["predicted_retail_price_won_per_kg"] = latest_prediction
    predictions["reference_retail_price_won_per_kg"] = prediction_baseline
    # 서비스 적재기가 signal 계산에 사용하는 표준 컬럼명입니다.
    predictions["retail_latest_available"] = prediction_baseline
    predictions["reference_price_age_days"] = pd.to_numeric(
        latest["retail_latest_age_days"], errors="coerce"
    ).to_numpy(dtype=float)
    global_radius = float(model_config["global_interval_radius"])
    interval_map = model_config["interval_radius_by_item_horizon"]
    lower: list[float] = []
    upper: list[float] = []
    for row, prediction in zip(predictions.itertuples(index=False), latest_prediction):
        radius = float(interval_map.get(f"{row.item_code}|{int(row.horizon)}", global_radius))
        lower.append(max(0.0, prediction - radius))
        upper.append(prediction + radius)
    predictions["prediction_interval_low"] = lower
    predictions["prediction_interval_high"] = upper
    for column in (
        "predicted_retail_price_won_per_kg",
        "prediction_interval_low",
        "prediction_interval_high",
        "reference_retail_price_won_per_kg",
        "retail_latest_available",
    ):
        predictions[column] = predictions[column].round(2)
    predictions["model_name"] = "CatBoostRegressor"
    predictions["training_rows"] = int(model_config["training_rows"])
    accuracy_by_item = model_config.get("prediction_accuracy_percent_by_item", {})
    wape_by_item = model_config.get("validation_wape_percent_by_item", {})
    predictions["confidence"] = (
        predictions["item_code"].astype(str).map(accuracy_by_item).round(2)
    )
    predictions["validation_wape_percent"] = (
        predictions["item_code"].astype(str).map(wape_by_item).round(2)
    )
    predictions["accuracy_metric"] = model_config.get("accuracy_metric")
    predictions["accuracy_basis"] = model_config.get("accuracy_basis")
    predictions["training_data_start_date"] = model_config.get("training_data_start_date")
    predictions["training_data_end_date"] = model_config.get("training_data_end_date")
    predictions["model_updated_at"] = model_config.get("model_updated_at")
    reasons = build_prediction_reasons(model, X_latest, latest, predictions, model_config)
    predictions["reason_summary"] = [reason["summary"] for reason in reasons]
    predictions["reason_direction"] = [reason["direction"] for reason in reasons]
    predictions["predicted_change_percent"] = [reason["predictedChangePercent"] for reason in reasons]
    predictions["reason_factors_json"] = [reason_to_json(reason["factors"]) for reason in reasons]
    predictions["reason_all_factors_json"] = [
        reason_to_json(reason["allFactors"]) for reason in reasons
    ]
    predictions["reason_method"] = [reason["method"] for reason in reasons]
    predictions["reason_warnings_json"] = [reason_to_json(reason["warnings"]) for reason in reasons]
    # 기준가가 없어 빠진 품목은 조용히 사라지면 안 된다. 호출부(pipeline)가
    # 메타데이터와 검증 리포트에 남겨 운영에서 눈에 띄게 한다.
    predictions.attrs["baseline_skipped_items"] = skipped_items
    return predictions
