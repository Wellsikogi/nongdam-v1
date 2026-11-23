from __future__ import annotations

import json
import math
from typing import Any

import numpy as np
import pandas as pd
from catboost import CatBoostRegressor, Pool


CATEGORY_LABELS = {
    "PRICE_TREND": "최근 소매·도매 가격 흐름",
    "FORECAST_RAIN": "주요 산지 강수 예보",
    "OBSERVED_RAIN": "최근 주요 산지 강수 이력",
    "TEMPERATURE": "주요 산지 기온",
    "SHIPMENT": "출하량과 주산지 비중",
    "SEASONAL": "계절과 예측 시점",
    "DATA_FRESHNESS": "기준가격의 최신성",
    "HISTORICAL_PATTERN": "품목의 과거 날짜별 가격 변화 패턴",
}
STABLE_CHANGE_THRESHOLD_PERCENT = 1.0


def _feature_category(feature: str) -> str | None:
    if feature == "item_code" or "status" in feature:
        return None
    if feature == "retail_latest_age_days":
        return "DATA_FRESHNESS"
    if feature.startswith("retail_") or feature.startswith("wholesale_"):
        return "PRICE_TREND"
    if feature.startswith("fc_") and "rain" in feature:
        return "FORECAST_RAIN"
    if feature.startswith("obs_") and "rain" in feature:
        return "OBSERVED_RAIN"
    if "temp" in feature:
        return "TEMPERATURE"
    if feature.startswith("ship_"):
        return "SHIPMENT"
    if feature in {
        "horizon",
        "horizon_category",
        "issue_hour",
        "month",
        "day_of_week",
        "day_of_year",
        "sin_day_of_year",
        "cos_day_of_year",
    }:
        return "SEASONAL"
    return None


def _feature_label(feature: str) -> str:
    if feature == "retail_latest_age_days":
        return "기준가격 경과일수"
    if feature == "retail_wholesale_gap" or feature == "retail_wholesale_ratio":
        return "소매·도매가격 차이"
    if feature.startswith("retail_"):
        return "최근 소매가격 흐름"
    if feature.startswith("wholesale_"):
        return "최근 도매가격 흐름"
    if "rain_probability" in feature:
        return "중기 강수확률"
    if feature.startswith("fc_") and "rain" in feature:
        return "단기 예상 강수량"
    if feature.startswith("obs_") and "rain" in feature:
        return "최근 누적 강수량"
    if feature.startswith("fc_") and "temp" in feature:
        return "예보 기온"
    if feature.startswith("obs_") and "temp" in feature:
        return "최근 관측 기온"
    if feature == "ship_total_qty_kg":
        return "전체 출하량"
    if feature.startswith("ship_share_"):
        return "주산지 출하비중"
    if feature.startswith("ship_qty_"):
        return "지역별 출하량"
    if feature in {"horizon", "horizon_category"}:
        return "예측 일수"
    return "계절·예측 시점"


def _usable_value(value: Any) -> bool:
    if isinstance(value, str):
        return value != "__MISSING__"
    return not pd.isna(value) and np.isfinite(float(value))


def _json_value(value: Any) -> str | float | int:
    if isinstance(value, str):
        return value
    number = float(value)
    return int(number) if number.is_integer() else round(number, 4)


def _price_effect_percent(log_contribution: float) -> float:
    return round(math.expm1(log_contribution) * 100, 3)


def _direction(value: float, *, stable_threshold: float = 0.0001) -> str:
    if value > stable_threshold:
        return "UP"
    if value < -stable_threshold:
        return "DOWN"
    return "STABLE"


def _summary(prediction_direction: str, factors: list[dict[str, Any]]) -> str:
    if prediction_direction == "STABLE":
        return "기준가격 대비 예상 변동 폭이 1% 이내로 작아 뚜렷한 상승·하락 신호가 없습니다."
    if not factors:
        return "최근 기준가격과 학습된 과거 흐름을 바탕으로 가격을 예측했습니다."
    phrases = [
        f"{factor['label']}({'상승' if factor['direction'] == 'UP' else '하락'})"
        for factor in factors[:2]
        if factor["direction"] != "STABLE"
    ]
    if prediction_direction == "STABLE":
        ending = "전체 결과는 기준가격과 비슷한 흐름으로 예측됐습니다."
    elif prediction_direction == "UP":
        ending = "기준가격보다 상승할 것으로 예측됐습니다."
    else:
        ending = "기준가격보다 하락할 것으로 예측됐습니다."
    return f"모델 반영 요인은 {', '.join(phrases)}이며, {ending}" if phrases else ending


def _period_summary(
    period_label: str,
    prediction_direction: str,
    average_price: float,
    change_percent: float,
    factors: list[dict[str, Any]],
) -> str:
    if prediction_direction == "STABLE":
        return (
            f"{period_label} 기준가격 대비 예상 변동 폭이 1% 이내로 작아 "
            f"뚜렷한 상승·하락 신호가 없습니다. 평균 {average_price:,.0f}원/kg"
            f"(기준가격 대비 {change_percent:+.2f}%)의 보합 흐름으로 예측됩니다."
        )
    phrases = [
        f"{factor['label']}({'상승' if factor['direction'] == 'UP' else '하락'})"
        for factor in factors[:2]
        if factor["direction"] != "STABLE"
    ]
    factor_text = (
        f"{', '.join(phrases)} 등의 요인이 반영되어 "
        if phrases
        else "최근 가격과 과거 흐름을 바탕으로 "
    )
    if prediction_direction == "UP":
        flow = "상승"
    elif prediction_direction == "DOWN":
        flow = "하락"
    else:
        flow = "보합"
    return (
        f"{period_label} {factor_text}평균 {average_price:,.0f}원/kg"
        f"(기준가격 대비 {change_percent:+.2f}%)의 {flow} 흐름으로 예측됩니다."
    )


def build_prediction_reasons(
    model: CatBoostRegressor,
    features: pd.DataFrame,
    latest: pd.DataFrame,
    predictions: pd.DataFrame,
    model_config: dict,
) -> list[dict[str, Any]]:
    """품목·Horizon별 평균 경로와 SHAP을 이용해 각 예측의 설명을 만듭니다."""
    feature_columns = list(model_config["feature_columns"])
    categorical = list(model_config["categorical_columns"])
    shap_values = np.asarray(
        model.get_feature_importance(
            Pool(features, cat_features=categorical),
            type="ShapValues",
        ),
        dtype=float,
    )
    if shap_values.shape != (len(features), len(feature_columns) + 1):
        raise ValueError(f"예상하지 못한 SHAP 결과 크기입니다: {shap_values.shape}")

    offsets = model_config.get("log_ratio_offset_by_item_horizon", {})
    reasons: list[dict[str, Any]] = []
    for row_number in range(len(features)):
        feature_row = features.iloc[row_number]
        latest_row = latest.iloc[row_number]
        prediction_row = predictions.iloc[row_number]
        grouped: dict[str, dict[str, Any]] = {}

        for feature_index, feature in enumerate(feature_columns):
            category = _feature_category(feature)
            value = feature_row[feature]
            if category is None or not _usable_value(value):
                continue
            contribution = float(shap_values[row_number, feature_index])
            group = grouped.setdefault(
                category,
                {"log_contribution": 0.0, "top_feature": feature, "top_value": value, "top_abs": -1.0},
            )
            group["log_contribution"] += contribution
            if abs(contribution) > group["top_abs"]:
                group.update(top_feature=feature, top_value=value, top_abs=abs(contribution))

        candidates: list[dict[str, Any]] = []
        offset = float(
            offsets.get(f"{latest_row['item_code']}|{int(latest_row['horizon'])}", 0.0)
        )
        if abs(offset) > 0.0001:
            candidates.append(
                {
                    "category": "HISTORICAL_PATTERN",
                    "label": CATEGORY_LABELS["HISTORICAL_PATTERN"],
                    "feature": "item_horizon_average_change",
                    "featureLabel": "과거 평균 가격 변화율",
                    "value": _price_effect_percent(offset),
                    "direction": _direction(offset),
                    "log_contribution": offset,
                }
            )

        for category, group in grouped.items():
            contribution = float(group["log_contribution"])
            if abs(contribution) <= 0.0001:
                continue
            candidates.append(
                {
                    "category": category,
                    "label": CATEGORY_LABELS[category],
                    "feature": group["top_feature"],
                    "featureLabel": _feature_label(group["top_feature"]),
                    "value": _json_value(group["top_value"]),
                    "direction": _direction(contribution),
                    "log_contribution": contribution,
                }
            )

        candidates.sort(key=lambda factor: abs(factor["log_contribution"]), reverse=True)
        total_strength = sum(abs(factor["log_contribution"]) for factor in candidates) or 1.0
        all_factors: list[dict[str, Any]] = []
        for factor in candidates:
            contribution = factor.pop("log_contribution")
            factor["contributionShare"] = round(abs(contribution) / total_strength, 4)
            factor["priceEffectPercent"] = _price_effect_percent(contribution)
            factor["logContribution"] = contribution
            all_factors.append(factor)
        factors = [
            {key: value for key, value in factor.items() if key != "logContribution"}
            for factor in all_factors[:3]
        ]

        reference_price = float(prediction_row["reference_retail_price_won_per_kg"])
        predicted_price = float(prediction_row["predicted_retail_price_won_per_kg"])
        change_percent = (predicted_price / reference_price - 1.0) * 100
        prediction_direction = _direction(
            change_percent, stable_threshold=STABLE_CHANGE_THRESHOLD_PERCENT
        )
        age_days = int(prediction_row["reference_price_age_days"])
        warnings = []
        if age_days > 14:
            warnings.append(f"기준가격이 {age_days}일 전 자료이므로 해석에 주의가 필요합니다.")
        reasons.append(
            {
                "summary": _summary(prediction_direction, factors),
                "direction": prediction_direction,
                "predictedChangePercent": round(change_percent, 2),
                "factors": factors,
                "allFactors": all_factors,
                "method": "CATBOOST_SHAP_RULE_V2",
                "warnings": warnings,
            }
        )
    return reasons


def _build_period_reason(group: pd.DataFrame, period_label: str) -> dict[str, Any]:
    reference_price = float(group["reference_retail_price_won_per_kg"].iloc[0])
    average_price = float(group["predicted_retail_price_won_per_kg"].mean())
    change_percent = (average_price / reference_price - 1.0) * 100
    prediction_direction = _direction(
        change_percent, stable_threshold=STABLE_CHANGE_THRESHOLD_PERCENT
    )

    grouped_factors: dict[str, dict[str, Any]] = {}
    for factors_json in group["reason_all_factors_json"]:
        for factor in json.loads(factors_json):
            category = str(factor["category"])
            log_contribution = float(factor["logContribution"])
            aggregate = grouped_factors.setdefault(
                category,
                {
                    "label": factor["label"],
                    "log_sum": 0.0,
                    "representative": factor,
                    "representative_abs": -1.0,
                },
            )
            aggregate["log_sum"] += log_contribution
            if abs(log_contribution) > aggregate["representative_abs"]:
                aggregate["representative"] = factor
                aggregate["representative_abs"] = abs(log_contribution)

    candidates: list[dict[str, Any]] = []
    for category, aggregate in grouped_factors.items():
        average_log = float(aggregate["log_sum"]) / len(group)
        if abs(average_log) <= 0.0001:
            continue
        representative = aggregate["representative"]
        candidates.append(
            {
                "category": category,
                "label": aggregate["label"],
                "direction": _direction(average_log),
                "averageLogContribution": average_log,
                "averagePriceEffectPercent": _price_effect_percent(average_log),
                "representativeFeature": representative["feature"],
                "representativeFeatureLabel": representative["featureLabel"],
            }
        )
    candidates.sort(key=lambda factor: abs(factor["averageLogContribution"]), reverse=True)
    total_strength = sum(abs(factor["averageLogContribution"]) for factor in candidates) or 1.0
    factors: list[dict[str, Any]] = []
    for factor in candidates[:3]:
        average_log = factor.pop("averageLogContribution")
        factor["contributionShare"] = round(abs(average_log) / total_strength, 4)
        factors.append(factor)

    return {
        "horizonFrom": int(group["horizon"].min()),
        "horizonTo": int(group["horizon"].max()),
        "targetDateFrom": pd.Timestamp(group["forecast_valid_date"].min()).date().isoformat(),
        "targetDateTo": pd.Timestamp(group["forecast_valid_date"].max()).date().isoformat(),
        "averagePredictedPrice": round(average_price, 2),
        "minimumPredictedPrice": float(group["predicted_retail_price_won_per_kg"].min()),
        "maximumPredictedPrice": float(group["predicted_retail_price_won_per_kg"].max()),
        "predictedChangePercent": round(change_percent, 2),
        "direction": prediction_direction,
        "summary": _period_summary(
            period_label, prediction_direction, average_price, change_percent, factors
        ),
        "factors": factors,
    }


def build_item_reason(group: pd.DataFrame) -> dict[str, Any]:
    """D+1~D+3과 D+4~D+7을 묶어 품목당 하나의 설명을 만듭니다."""
    short_group = group.loc[group["horizon"].between(1, 3)].sort_values("horizon")
    mid_group = group.loc[group["horizon"].between(4, 7)].sort_values("horizon")
    if list(short_group["horizon"].astype(int)) != [1, 2, 3]:
        raise ValueError("단기 이유 생성에는 D+1~D+3 예측이 모두 필요합니다.")
    if list(mid_group["horizon"].astype(int)) != [4, 5, 6, 7]:
        raise ValueError("중기 이유 생성에는 D+4~D+7 예측이 모두 필요합니다.")

    short_term = _build_period_reason(short_group, "단기적으로")
    mid_term = _build_period_reason(mid_group, "중기적으로")
    warnings = sorted(
        {
            warning
            for warnings_json in group["reason_warnings_json"]
            for warning in json.loads(warnings_json)
        }
    )
    return {
        "summary": f"{short_term['summary']} {mid_term['summary']}",
        "shortTerm": short_term,
        "midTerm": mid_term,
        "method": "CATBOOST_SHAP_PERIOD_RULE_V2",
        "warnings": warnings,
    }


def reason_to_json(reason: Any) -> str:
    return json.dumps(reason, ensure_ascii=False, separators=(",", ":"))
