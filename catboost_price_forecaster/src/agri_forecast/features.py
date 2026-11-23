from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


PRICE_LAGS = (1, 2, 3, 7, 14, 28)
ROLL_WINDOWS = (7, 14, 28)
WEATHER_METRICS = ("avg_temp", "min_temp", "max_temp", "rainfall_mean", "rainfall_max")
RAINFALL_SUM_WINDOWS = (3, 7, 14)
HEAVY_RAIN_THRESHOLDS = (30, 50, 80, 100)  # 예상 일강수량별 호우 강도를 구분하는 기준(mm)입니다.
HIGH_RAIN_PROBABILITY_THRESHOLDS = (70, 80, 90)  # 중기예보에서 비 가능성이 높은 지역을 구분하는 기준(%)입니다.
TEMPERATURE_CHANGE_METRICS = ("avg_temp", "min_temp", "max_temp")
OBSERVED_DERIVED_METRICS = (
    *(f"{metric}_sum_{window}" for metric in ("rainfall_mean", "rainfall_max") for window in RAINFALL_SUM_WINDOWS),
    *(f"{metric}_change_1d" for metric in TEMPERATURE_CHANGE_METRICS),
)
FORECAST_METRICS = (
    "forecast_avg_temp",
    "forecast_min_temp",
    "forecast_max_temp",
    "forecast_rainfall",
    "forecast_rain_probability",
)
# 1차 날씨 피처 축소: 실제 날씨 값은 유지하고 중요도 0인 coverage만 제외합니다.
DROP_REGIONAL_OBSERVED_METRICS: tuple[str, ...] = ()
DROP_REGIONAL_FORECAST_METRICS = ("rainfall", "rain_probability")
DROP_WEIGHTED_FORECAST_METRICS = ("rainfall", "rain_probability")
DROP_WEIGHTED_OBSERVED_METRICS = (
    "avg_temp",
    "min_temp",
    "max_temp",
    "rainfall_mean",
    "rainfall_max",
    "rainfall_mean_sum_3",
    "rainfall_mean_sum_7",
    "rainfall_max_sum_3",
    "rainfall_max_sum_7",
    "avg_temp_change_1d",
    "min_temp_change_1d",
    "max_temp_change_1d",
)
USABLE_SHIPMENT_STATUSES = frozenset({"COMPLETE", "USABLE_PARTIAL_MAPPING"})


@dataclass
class FeatureSets:
    training: pd.DataFrame
    latest: pd.DataFrame
    metadata: dict


def _numeric(frame: pd.DataFrame, columns: tuple[str, ...] | list[str]) -> None:
    for column in columns:
        if column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")


def build_price_features(price_daily: pd.DataFrame) -> pd.DataFrame:
    frame = price_daily.copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="raise").dt.normalize()
    _numeric(frame, ["retail_price_mean", "wholesale_price_mean"])
    frame = frame.sort_values(["item_code", "date"]).reset_index(drop=True)
    group = frame.groupby("item_code", sort=False)
    latest_retail_date = frame["date"].where(frame["retail_price_mean"].notna()).groupby(
        frame["item_code"], sort=False
    ).ffill()
    frame["retail_latest_available"] = group["retail_price_mean"].ffill()
    frame["retail_latest_age_days"] = (frame["date"] - latest_retail_date).dt.days + 1
    for source, short in (("retail_price_mean", "retail"), ("wholesale_price_mean", "wholesale")):
        for lag in PRICE_LAGS:
            frame[f"{short}_lag_{lag}"] = group[source].shift(lag - 1)
        available_price = group[source].shift(0)
        by_item = available_price.groupby(frame["item_code"], sort=False)
        for window in ROLL_WINDOWS:
            frame[f"{short}_roll_mean_{window}"] = by_item.transform(
                lambda values: values.rolling(window, min_periods=max(2, window // 3)).mean()
            )
            frame[f"{short}_roll_std_{window}"] = by_item.transform(
                lambda values: values.rolling(window, min_periods=max(2, window // 3)).std()
            )
        for period in (1, 7, 28):
            denominator = frame[f"{short}_lag_{period + 1 if period == 1 else period}"]
            frame[f"{short}_change_{period}d"] = frame[f"{short}_lag_1"].div(
                denominator.where(denominator.ne(0))
            ) - 1
    frame["retail_wholesale_gap"] = frame["retail_lag_1"] - frame["wholesale_lag_1"]
    frame["retail_wholesale_ratio"] = frame["retail_lag_1"].div(
        frame["wholesale_lag_1"].where(frame["wholesale_lag_1"].ne(0))
    )
    if "retail_price_status" in frame.columns:
        frame["retail_status_lag1"] = frame["retail_price_status"]
    if "wholesale_price_status" in frame.columns:
        frame["wholesale_status_lag1"] = frame["wholesale_price_status"]
    frame["as_of_date"] = frame["date"] + pd.Timedelta(days=1)
    keep = ["as_of_date", "item_code"] + [
        column
        for column in frame.columns
        if column.startswith(("retail_lag_", "wholesale_lag_", "retail_roll_", "wholesale_roll_"))
        or "_change_" in column
        or column
        in {
            "retail_wholesale_gap",
            "retail_wholesale_ratio",
            "retail_latest_available",
            "retail_latest_age_days",
        }
        or column.endswith("_status_lag1")
    ]
    return frame[keep]


def build_observed_weather_features(weather_daily: pd.DataFrame) -> pd.DataFrame:
    frame = weather_daily.copy()
    frame["weather_date"] = pd.to_datetime(frame["weather_date"], errors="raise").dt.normalize()
    frame["region_code"] = pd.to_numeric(frame["region_code"], errors="raise").astype(int)
    _numeric(frame, list(WEATHER_METRICS))
    frame = frame.sort_values(["region_code", "weather_date"]).reset_index(drop=True)
    weather_group = frame.groupby("region_code", sort=False)
    for metric in WEATHER_METRICS:
        frame[f"{metric}_roll7"] = weather_group[metric].transform(
            lambda values: values.rolling(7, min_periods=3).mean()
        )
    for metric in ("rainfall_mean", "rainfall_max"):
        for window in RAINFALL_SUM_WINDOWS:
            frame[f"{metric}_sum_{window}"] = weather_group[metric].transform(
                lambda values, size=window: values.rolling(size, min_periods=size).sum()
            )
    for metric in TEMPERATURE_CHANGE_METRICS:
        frame[f"{metric}_change_1d"] = weather_group[metric].diff(1)
    frame["as_of_date"] = frame["weather_date"] + pd.Timedelta(days=1)
    values = (
        list(WEATHER_METRICS)
        + [f"{metric}_roll7" for metric in WEATHER_METRICS]
        + list(OBSERVED_DERIVED_METRICS)
    )
    pivot = frame.pivot_table(index="as_of_date", columns="region_code", values=values, aggfunc="last")
    pivot.columns = [f"obs_{metric}_r{int(region)}" for metric, region in pivot.columns]
    return pivot.reset_index()


def build_forecast_features(forecast: pd.DataFrame) -> pd.DataFrame:
    frame = forecast.copy()
    frame["forecast_issued_at"] = pd.to_datetime(frame["forecast_issued_at"], errors="raise", utc=True)
    frame["forecast_valid_date"] = pd.to_datetime(frame["forecast_valid_date"], errors="raise").dt.normalize()
    frame["region_code"] = pd.to_numeric(frame["region_code"], errors="raise").astype(int)
    _numeric(frame, list(FORECAST_METRICS))
    frame["as_of_date"] = (
        frame["forecast_issued_at"].dt.tz_convert("Asia/Seoul").dt.tz_localize(None).dt.normalize()
    )
    frame["horizon"] = (frame["forecast_valid_date"] - frame["as_of_date"]).dt.days.astype(int)
    short_mask = frame["horizon"].between(1, 3)
    medium_mask = frame["horizon"].between(4, 7)
    frame.loc[short_mask, "forecast_rain_probability"] = np.nan
    frame.loc[medium_mask, ["forecast_avg_temp", "forecast_rainfall"]] = np.nan
    frame = frame.sort_values("forecast_issued_at").drop_duplicates(
        ["as_of_date", "horizon", "region_code"], keep="last"
    )
    index = ["as_of_date", "horizon", "forecast_valid_date"]
    pivot = frame.pivot_table(index=index, columns="region_code", values=list(FORECAST_METRICS), aggfunc="last")
    pivot.columns = [f"fc_{metric.removeprefix('forecast_')}_r{int(region)}" for metric, region in pivot.columns]
    pivot = pivot.reset_index()
    issued = frame.groupby(index, as_index=False)["forecast_issued_at"].max()
    result = pivot.merge(issued, on=index, how="left")
    result["issue_hour"] = result["forecast_issued_at"].dt.tz_convert("Asia/Seoul").dt.hour.astype(str)
    result["forecast_type"] = np.where(result["horizon"].le(3), "SHORT_TERM", "MID_TERM")
    return result


def build_shipment_features(shipment: pd.DataFrame) -> pd.DataFrame:
    frame = shipment.copy()
    frame["shipment_month"] = pd.to_datetime(frame["shipment_month"], errors="raise").dt.normalize()
    frame["shipment_available_at"] = pd.to_datetime(frame["shipment_available_at"], errors="raise", utc=True)
    frame["region_code"] = pd.to_numeric(frame["region_code"], errors="raise").astype(int)
    _numeric(frame, ["shipment_qty_kg", "shipment_share", "shipment_mapping_coverage"])
    if "shipment_data_status" not in frame.columns:
        frame["shipment_data_status"] = np.where(frame["shipment_share"].notna(), "COMPLETE", "MISSING")
    unusable = ~frame["shipment_data_status"].isin(USABLE_SHIPMENT_STATUSES)
    frame.loc[unusable, ["shipment_qty_kg", "shipment_share"]] = np.nan
    index = ["shipment_available_at", "shipment_month", "item_code"]
    pivot = frame.pivot_table(index=index, columns="region_code", values=["shipment_share", "shipment_qty_kg"], aggfunc="last")
    pivot.columns = [f"ship_{'share' if metric == 'shipment_share' else 'qty'}_r{int(region)}" for metric, region in pivot.columns]
    pivot = pivot.reset_index()
    summary = frame.groupby(index, as_index=False).agg(
        ship_total_qty_kg=("shipment_qty_kg", lambda x: x.sum(min_count=1)),
        ship_status=("shipment_data_status", "first"),
    )
    # 값이 모두 NaN인 불완전 품목-월도 남겨야 이전의 오래된 출하비중이 최신값처럼 붙지 않습니다.
    return summary.merge(pivot, on=index, how="left").sort_values("shipment_available_at")


def _attach_shipments(samples: pd.DataFrame, shipments: pd.DataFrame) -> pd.DataFrame:
    pieces: list[pd.DataFrame] = []
    ship_columns = [column for column in shipments.columns if column != "item_code"]
    for item_code, left in samples.groupby("item_code", sort=False):
        right = shipments.loc[shipments["item_code"].eq(item_code), ship_columns]
        left = left.sort_values("forecast_issued_at")
        if right.empty:
            pieces.append(left)
            continue
        pieces.append(
            pd.merge_asof(
                left,
                right.sort_values("shipment_available_at"),
                left_on="forecast_issued_at",
                right_on="shipment_available_at",
                direction="backward",
                allow_exact_matches=True,
            )
        )
    return pd.concat(pieces, ignore_index=True)


def _add_weighted_weather(frame: pd.DataFrame) -> None:
    for source_prefix, metrics in (
        ("fc", ("avg_temp", "min_temp", "max_temp", "rainfall", "rain_probability")),
        ("obs", WEATHER_METRICS + OBSERVED_DERIVED_METRICS),
    ):
        for metric in metrics:
            value_columns = [f"{source_prefix}_{metric}_r{region}" for region in range(1, 17)]
            weight_columns = [f"ship_share_r{region}" for region in range(1, 17)]
            if not all(column in frame.columns for column in value_columns + weight_columns):
                continue
            values = frame[value_columns]
            weights = frame[weight_columns].set_axis(value_columns, axis=1)
            valid_weights = weights.where(values.notna())
            denominator = valid_weights.sum(axis=1, min_count=1)
            frame[f"weighted_{source_prefix}_{metric}"] = (values * weights).sum(axis=1, min_count=1) / denominator
            frame[f"coverage_{source_prefix}_{metric}"] = denominator


def _add_extreme_rain_features(frame: pd.DataFrame) -> None:
    """지역별 예보와 출하비중을 결합해 품목별 폭우 노출도를 계산합니다."""
    rain_columns = [f"fc_rainfall_r{region}" for region in range(1, 17)]
    probability_columns = [f"fc_rain_probability_r{region}" for region in range(1, 17)]
    weight_columns = [f"ship_share_r{region}" for region in range(1, 17)]
    if not all(column in frame.columns for column in rain_columns + probability_columns + weight_columns):
        return

    weights = frame[weight_columns].copy()

    def add_exposure_features(value_columns: list[str], prefix: str, thresholds: tuple[int, ...]) -> None:
        values = frame[value_columns]
        aligned_weights = weights.set_axis(value_columns, axis=1)
        valid_weights = aligned_weights.where(values.notna())
        denominator = valid_weights.sum(axis=1, min_count=1)
        producing_values = values.where(aligned_weights.gt(0))
        frame[f"{prefix}_max_production_region"] = producing_values.max(axis=1)
        for threshold in thresholds:
            affected_weights = valid_weights.mul(values.ge(threshold).astype(float))
            frame[f"{prefix}_shipment_share_ge_{threshold}"] = affected_weights.sum(
                axis=1, min_count=1
            ).div(denominator)
        lowest_threshold = thresholds[0]
        excess = values.sub(lowest_threshold).clip(lower=0)
        frame[f"{prefix}_weighted_excess_{lowest_threshold}"] = excess.mul(valid_weights).sum(
            axis=1, min_count=1
        ).div(denominator)

    # D+1~D+3은 강수량으로 호우 지역의 출하비중과 기준 초과 강수량을 계산합니다.
    add_exposure_features(rain_columns, "fc_rain", HEAVY_RAIN_THRESHOLDS)
    # D+4~D+7은 강수량이 없으므로 강수확률이 높은 지역의 출하비중을 계산합니다.
    add_exposure_features(
        probability_columns,
        "fc_rain_probability",
        HIGH_RAIN_PROBABILITY_THRESHOLDS,
    )

    # D+1부터 각 예측일까지 내린다고 예상되는 누적 강수량으로 연속 호우 영향을 표현합니다.
    ordered = frame.sort_values(["as_of_date", "item_code", "horizon"])
    short_mask = ordered["horizon"].between(1, 3)
    cumulative = ordered[rain_columns].where(short_mask).groupby(
        [ordered["as_of_date"], ordered["item_code"]], sort=False
    ).cumsum()
    ordered_weights = ordered[weight_columns].set_axis(rain_columns, axis=1)
    valid_weights = ordered_weights.where(cumulative.notna())
    denominator = valid_weights.sum(axis=1, min_count=1)
    cumulative_weighted = cumulative.mul(valid_weights).sum(axis=1, min_count=1).div(denominator)
    cumulative_max = cumulative.where(ordered_weights.gt(0)).max(axis=1)
    frame.loc[ordered.index, "fc_rain_cumulative_weighted"] = cumulative_weighted
    frame.loc[ordered.index, "fc_rain_cumulative_max_production_region"] = cumulative_max
    frame["fc_rain_recent7_plus_forecast"] = (
        frame["weighted_obs_rainfall_mean_sum_7"] + frame["fc_rain_cumulative_weighted"]
    )

    # D+1~D+3의 폭우 요약을 D+4~D+7 행에도 전달해 지연된 출하·가격 영향을 학습합니다.
    group_keys = [ordered["as_of_date"], ordered["item_code"]]
    medium_mask = ordered["horizon"].between(4, 7)
    short_rain = ordered[rain_columns].where(short_mask)
    short_total_by_region = short_rain.groupby(group_keys, sort=False).transform("sum", min_count=1)
    short_max_by_region = short_rain.groupby(group_keys, sort=False).transform("max")
    short_weighted = ordered["weighted_fc_rainfall"].where(short_mask)
    short_total_weighted = short_weighted.groupby(group_keys, sort=False).transform("sum", min_count=1)
    short_max_daily_weighted = short_weighted.groupby(group_keys, sort=False).transform("max")
    peak_weighted = short_weighted.groupby(group_keys, sort=False).transform("max")
    peak_horizon = ordered["horizon"].where(short_weighted.eq(peak_weighted)).groupby(
        group_keys, sort=False
    ).transform("min")

    short_valid_weights = ordered_weights.where(short_max_by_region.notna())
    short_denominator = short_valid_weights.sum(axis=1, min_count=1)
    frame.loc[ordered.index, "fc_short_rain_total_weighted"] = short_total_weighted.where(medium_mask)
    frame.loc[ordered.index, "fc_short_rain_max_daily_weighted"] = short_max_daily_weighted.where(
        medium_mask
    )
    frame.loc[ordered.index, "fc_short_rain_max_daily_production_region"] = short_max_by_region.where(
        ordered_weights.gt(0)
    ).max(axis=1).where(medium_mask)
    frame.loc[ordered.index, "fc_short_rain_total_max_production_region"] = short_total_by_region.where(
        ordered_weights.gt(0)
    ).max(axis=1).where(medium_mask)
    for threshold in HEAVY_RAIN_THRESHOLDS:
        affected_weights = short_valid_weights.mul(short_max_by_region.ge(threshold).astype(float))
        affected_share = affected_weights.sum(axis=1, min_count=1).div(short_denominator)
        frame.loc[ordered.index, f"fc_short_rain_shipment_share_ge_{threshold}"] = affected_share.where(
            medium_mask
        )
    frame.loc[ordered.index, "fc_short_rain_days_after_peak"] = (
        ordered["horizon"] - peak_horizon
    ).where(medium_mask)
    frame.loc[ordered.index, "fc_short_rain_recent7_plus_total"] = (
        ordered["weighted_obs_rainfall_mean_sum_7"] + short_total_weighted
    ).where(medium_mask)


def _reduce_weather_features(frame: pd.DataFrame) -> int:
    """정보가 없는 coverage 피처를 제거하고 제거 개수를 반환합니다."""
    drop_columns = [column for column in frame.columns if column.startswith("coverage_")]
    for metric in DROP_REGIONAL_OBSERVED_METRICS:
        drop_columns.extend(f"obs_{metric}_r{region}" for region in range(1, 17))
    for metric in DROP_REGIONAL_FORECAST_METRICS:
        drop_columns.extend(f"fc_{metric}_r{region}" for region in range(1, 17))
    drop_columns.extend(f"weighted_fc_{metric}" for metric in DROP_WEIGHTED_FORECAST_METRICS)
    drop_columns.extend(f"weighted_obs_{metric}" for metric in DROP_WEIGHTED_OBSERVED_METRICS)
    existing = sorted(set(drop_columns).intersection(frame.columns))
    frame.drop(columns=existing, inplace=True)
    return len(existing)


def _attach_price_features(
    samples: pd.DataFrame, price_features: pd.DataFrame
) -> pd.DataFrame:
    """as_of_date 마다 그 시점에 구할 수 있던 가장 최근 가격 피처를 붙인다.

    as_of_date 격자는 날씨 예보가 만든다. 예보는 매일 나오지만 가격 Gold 는
    주말·공휴일에 쉬고 수집도 하루이틀 늦어서, 격자가 가격보다 늘 앞선다.
    날짜가 정확히 맞는 것만 붙이면(예전의 left join) 가장 최근 격자 날짜에는
    가격 피처가 하나도 붙지 않아 기준가(retail_latest_available)가 전 품목
    NaN 이 되고, 추론이 통째로 실패한다. 2026-07-31 이후 예측이 멈춘 원인이
    이것이었다.

    이 피처의 이름이 말하듯 값은 "가장 최근에 구할 수 있던 소매가"이고, 얼마나
    낡았는지는 retail_latest_age_days 가 따로 들고 다닌다(발행기도 14일이 넘으면
    경고한다). 그러니 날짜가 딱 맞지 않아도 직전 값을 가져오고 나이만 늘리는
    것이 원래 의도대로다.
    """
    price = price_features.sort_values(["as_of_date", "item_code"]).copy()
    # 어느 날짜에서 가져왔는지 알아야 나이를 늘릴 수 있다.
    price["_price_as_of"] = price["as_of_date"]
    left = samples.sort_values(["as_of_date", "item_code"]).reset_index(drop=True)

    merged = pd.merge_asof(
        left,
        price,
        on="as_of_date",
        by="item_code",
        direction="backward",
    )
    carried_days = (merged["as_of_date"] - merged["_price_as_of"]).dt.days.fillna(0)
    if "retail_latest_age_days" in merged.columns:
        merged["retail_latest_age_days"] = merged["retail_latest_age_days"] + carried_days
    return merged.drop(columns=["_price_as_of"])


def build_feature_sets(tables: dict[str, pd.DataFrame]) -> FeatureSets:
    price_features = build_price_features(tables["price_daily"])
    observed = build_observed_weather_features(tables["regional_weather_daily"])
    forecast = build_forecast_features(tables["regional_weather_forecast"])
    shipments = build_shipment_features(tables["regional_shipment_monthly"])
    items = tables["item_master"][["item_code", "item_name"]].drop_duplicates().copy()

    samples = forecast.merge(items, how="cross")
    samples = _attach_price_features(samples, price_features)
    samples = samples.merge(observed, on="as_of_date", how="left")
    samples = _attach_shipments(samples, shipments)
    _add_weighted_weather(samples)
    _add_extreme_rain_features(samples)
    removed_weather_feature_count = _reduce_weather_features(samples)

    samples["month"] = samples["forecast_valid_date"].dt.month
    samples["day_of_week"] = samples["forecast_valid_date"].dt.dayofweek
    samples["day_of_year"] = samples["forecast_valid_date"].dt.dayofyear
    samples["sin_day_of_year"] = np.sin(2 * np.pi * samples["day_of_year"] / 365.25)
    samples["cos_day_of_year"] = np.cos(2 * np.pi * samples["day_of_year"] / 365.25)
    samples["horizon_category"] = samples["horizon"].astype(str)

    price = tables["price_daily"].copy()
    price["forecast_valid_date"] = pd.to_datetime(price["date"], errors="raise").dt.normalize()
    price["target_price"] = pd.to_numeric(price["retail_price_mean"], errors="coerce")
    if "retail_price_status" in price.columns:
        price.loc[price["retail_price_status"].ne("COMPLETE"), "target_price"] = np.nan
    target = price[["forecast_valid_date", "item_code", "target_price"]]
    training = samples.merge(target, on=["forecast_valid_date", "item_code"], how="left")
    training = training.loc[training["target_price"].notna()].sort_values(["as_of_date", "item_code", "horizon"])

    latest_date = samples["as_of_date"].max()
    latest = samples.loc[samples["as_of_date"].eq(latest_date)].sort_values(["item_code", "horizon"])
    metadata = {
        "training_rows": int(len(training)),
        "latest_as_of_date": latest_date.strftime("%Y-%m-%d"),
        "latest_prediction_rows": int(len(latest)),
        "feature_source_rows": int(len(samples)),
        "removed_weather_feature_count": removed_weather_feature_count,
    }
    return FeatureSets(training=training.reset_index(drop=True), latest=latest.reset_index(drop=True), metadata=metadata)
