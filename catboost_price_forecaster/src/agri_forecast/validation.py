from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import pandas as pd


EXPECTED_REGIONS = {
    1: "서울",
    2: "부산",
    3: "대구",
    4: "인천",
    5: "광주",
    6: "대전",
    7: "울산",
    8: "경기",
    9: "강원",
    10: "충북",
    11: "충남",
    12: "전북",
    13: "전남",
    14: "경북",
    15: "경남",
    16: "제주",
}
SHIPMENT_SHARE_SUM_TOLERANCE = 1e-3
USABLE_SHIPMENT_STATUSES = frozenset({"COMPLETE", "USABLE_PARTIAL_MAPPING"})


class BundleValidationError(ValueError):
    """입력 CSV 묶음이 학습 계약을 만족하지 않을 때 발생한다."""


@dataclass(frozen=True)
class FileSpec:
    prefix: str
    required: tuple[str, ...]
    key: tuple[str, ...]


FILE_SPECS: dict[str, FileSpec] = {
    "item_master": FileSpec("item_master", ("item_code", "item_name"), ("item_code",)),
    "region_master": FileSpec("region_master", ("region_code", "region_name"), ("region_code",)),
    "price_daily": FileSpec(
        "price_daily",
        ("date", "item_code", "retail_price_mean", "wholesale_price_mean"),
        ("date", "item_code"),
    ),
    "regional_shipment_monthly": FileSpec(
        "regional_shipment_monthly",
        (
            "shipment_month",
            "item_code",
            "region_code",
            "shipment_qty_kg",
            "shipment_share",
            "shipment_available_at",
        ),
        ("shipment_month", "item_code", "region_code"),
    ),
    "regional_weather_daily": FileSpec(
        "regional_weather_daily",
        ("weather_date", "region_code", "avg_temp", "min_temp", "max_temp", "rainfall_mean", "rainfall_max"),
        ("weather_date", "region_code"),
    ),
    "regional_weather_forecast": FileSpec(
        "regional_weather_forecast",
        (
            "forecast_issued_at",
            "forecast_valid_date",
            "region_code",
            "forecast_avg_temp",
            "forecast_min_temp",
            "forecast_max_temp",
            "forecast_rainfall",
            "forecast_rain_probability",
        ),
        ("forecast_issued_at", "forecast_valid_date", "region_code"),
    ),
}


def resolve_bundle_files(input_dir: str | Path) -> dict[str, Path]:
    root = Path(input_dir)
    if not root.is_dir():
        raise BundleValidationError(f"입력 폴더가 없습니다: {root}")
    csv_files = list(root.glob("*.csv"))
    resolved: dict[str, Path] = {}
    errors: list[str] = []
    for name, spec in FILE_SPECS.items():
        matches = sorted(p for p in csv_files if p.stem.lower().startswith(spec.prefix))
        if len(matches) == 1:
            resolved[name] = matches[0]
        elif not matches:
            errors.append(f"{spec.prefix}*.csv 파일이 없습니다")
        else:
            errors.append(f"{spec.prefix}*.csv 파일이 여러 개입니다: {[p.name for p in matches]}")
    if errors:
        raise BundleValidationError("; ".join(errors))
    return resolved


def load_tables(input_dir: str | Path) -> tuple[dict[str, pd.DataFrame], dict[str, str]]:
    files = resolve_bundle_files(input_dir)
    tables = {name: pd.read_csv(path, encoding="utf-8-sig", low_memory=False) for name, path in files.items()}
    return tables, {name: path.name for name, path in files.items()}


def _parse_date(series: pd.Series, label: str, *, utc: bool = False) -> pd.Series:
    parsed = pd.to_datetime(series, errors="coerce", utc=utc)
    bad = int(parsed.isna().sum() - series.isna().sum())
    if bad:
        raise BundleValidationError(f"{label} 날짜 형식 오류 {bad}건")
    return parsed


def _require_tables(tables: dict[str, pd.DataFrame], names: Iterable[str]) -> None:
    missing = [name for name in names if name not in tables]
    if missing:
        raise BundleValidationError(f"필수 데이터가 없습니다: {', '.join(missing)}")


def _check_numeric_range(
    frame: pd.DataFrame,
    dataset: str,
    column: str,
    errors: list[str],
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> pd.Series:
    values = pd.to_numeric(frame[column], errors="coerce")
    invalid_format = int((frame[column].notna() & values.isna()).sum())
    if invalid_format:
        errors.append(f"{dataset}.{column}: 숫자 형식 오류 {invalid_format}건")
    invalid_range = pd.Series(False, index=frame.index)
    if minimum is not None:
        invalid_range |= values.lt(minimum)
    if maximum is not None:
        invalid_range |= values.gt(maximum)
    if invalid_range.any():
        bound = f"{minimum if minimum is not None else '-∞'}~{maximum if maximum is not None else '∞'}"
        errors.append(f"{dataset}.{column}: 허용 범위 {bound} 밖의 값 {int(invalid_range.sum())}건")
    return values


def validate_tables(tables: dict[str, pd.DataFrame]) -> dict:
    _require_tables(tables, FILE_SPECS)
    errors: list[str] = []
    warnings: list[str] = []
    datasets: dict[str, dict] = {}

    for name, spec in FILE_SPECS.items():
        frame = tables[name]
        missing_columns = [column for column in spec.required if column not in frame.columns]
        if missing_columns:
            errors.append(f"{name}: 필수 컬럼 누락 {missing_columns}")
            continue
        duplicate_count = int(frame.duplicated(list(spec.key)).sum())
        if duplicate_count:
            errors.append(f"{name}: 기본키 중복 {duplicate_count}건")
        null_keys = int(frame[list(spec.key)].isna().any(axis=1).sum())
        if null_keys:
            errors.append(f"{name}: 기본키 결측 {null_keys}건")
        datasets[name] = {
            "rows": int(len(frame)),
            "columns": int(len(frame.columns)),
            "duplicate_keys": duplicate_count,
        }

    if errors:
        raise BundleValidationError(" | ".join(errors))

    items = set(tables["item_master"]["item_code"].astype(str))
    region_master = tables["region_master"].copy()
    region_codes = pd.to_numeric(region_master["region_code"], errors="coerce")
    invalid_region_codes = int((region_master["region_code"].notna() & region_codes.isna()).sum())
    if invalid_region_codes:
        errors.append(f"region_master.region_code: 숫자 형식 오류 {invalid_region_codes}건")
    regions = set(region_codes.dropna().astype(int))
    expected_region_codes = set(EXPECTED_REGIONS)
    if regions != expected_region_codes:
        errors.append(
            "region_master: 지역 코드는 정확히 1~16이어야 합니다. "
            f"누락={sorted(expected_region_codes - regions)}, 추가={sorted(regions - expected_region_codes)}"
        )
    actual_region_names = {
        int(code): str(name).strip()
        for code, name in zip(region_codes, region_master["region_name"])
        if pd.notna(code) and pd.notna(name)
    }
    name_mismatches = {
        code: {"expected": name, "actual": actual_region_names.get(code)}
        for code, name in EXPECTED_REGIONS.items()
        if actual_region_names.get(code) != name
    }
    if name_mismatches:
        errors.append(f"region_master: 지역 코드·이름 매핑 불일치 {name_mismatches}")
    for name in ("price_daily", "regional_shipment_monthly"):
        dataset_items = set(tables[name]["item_code"].dropna().astype(str))
        missing = items - dataset_items
        unknown = dataset_items - items
        if missing or unknown:
            errors.append(
                f"{name}: item_master와 품목 집합 불일치, "
                f"누락={sorted(missing)}, 추가={sorted(unknown)}"
            )
    for name in ("regional_shipment_monthly", "regional_weather_daily", "regional_weather_forecast"):
        values = set(pd.to_numeric(tables[name]["region_code"], errors="coerce").dropna().astype(int))
        unknown = values - regions
        if unknown:
            errors.append(f"{name}: region_master에 없는 지역 {sorted(unknown)}")

    expected_region_count = len(EXPECTED_REGIONS)
    regional_group_keys = {
        "regional_shipment_monthly": ["shipment_month", "item_code"],
        "regional_weather_daily": ["weather_date"],
        "regional_weather_forecast": ["forecast_issued_at", "forecast_valid_date"],
    }
    for name, group_keys in regional_group_keys.items():
        frame = tables[name]
        counts = frame.groupby(group_keys, dropna=False)["region_code"].nunique()
        incomplete_groups = int(counts.ne(expected_region_count).sum())
        if incomplete_groups:
            errors.append(f"{name}: {expected_region_count}개 지역이 완전하지 않은 그룹 {incomplete_groups}개")

    price = tables["price_daily"]
    for column in ("retail_price_mean", "wholesale_price_mean"):
        _check_numeric_range(price, "price_daily", column, errors, minimum=0)
    usable_retail = pd.to_numeric(price["retail_price_mean"], errors="coerce").gt(0)
    items_without_retail = sorted(items - set(price.loc[usable_retail, "item_code"].astype(str)))
    if items_without_retail:
        errors.append(f"price_daily: 사용 가능한 소매가격이 전혀 없는 품목 {items_without_retail}")

    shipment = tables["regional_shipment_monthly"]
    _check_numeric_range(shipment, "regional_shipment_monthly", "shipment_qty_kg", errors, minimum=0)
    for column in (
        "mapped_shipment_qty_kg",
        "unmapped_origin_qty_kg",
        "unknown_variety_qty_kg",
        "invalid_quantity_row_count",
    ):
        if column in shipment.columns:
            _check_numeric_range(shipment, "regional_shipment_monthly", column, errors, minimum=0)
    shipment_share = _check_numeric_range(
        shipment, "regional_shipment_monthly", "shipment_share", errors, minimum=0, maximum=1
    )
    if "shipment_mapping_coverage" in shipment.columns:
        _check_numeric_range(
            shipment,
            "regional_shipment_monthly",
            "shipment_mapping_coverage",
            errors,
            minimum=0,
            maximum=1,
        )
    shipment_for_sum = shipment.assign(_share_numeric=shipment_share)
    if "shipment_data_status" in shipment.columns:
        complete_group = shipment_for_sum.groupby(["shipment_month", "item_code"])["shipment_data_status"].transform(
            lambda values: values.fillna("MISSING").isin(USABLE_SHIPMENT_STATUSES).all()
        )
        shipment_for_sum = shipment_for_sum.loc[complete_group]
    else:
        shipment_for_sum = shipment_for_sum.loc[shipment_for_sum["_share_numeric"].notna()]
    share_sums = shipment_for_sum.groupby(["shipment_month", "item_code"])["_share_numeric"].sum(min_count=1)
    invalid_share_sums = share_sums.loc[share_sums.sub(1.0).abs().gt(SHIPMENT_SHARE_SUM_TOLERANCE)]
    if not invalid_share_sums.empty:
        examples = {str(key): round(float(value), 6) for key, value in invalid_share_sums.head(5).items()}
        errors.append(
            "regional_shipment_monthly: 사용 가능 그룹의 shipment_share 합이 1이 아닌 그룹 "
            f"{len(invalid_share_sums)}개, 예시={examples}"
        )

    observed_weather = tables["regional_weather_daily"]
    for column in ("rainfall_mean", "rainfall_max"):
        _check_numeric_range(observed_weather, "regional_weather_daily", column, errors, minimum=0)

    forecast = tables["regional_weather_forecast"]
    _check_numeric_range(forecast, "regional_weather_forecast", "forecast_rainfall", errors, minimum=0)
    _check_numeric_range(
        forecast,
        "regional_weather_forecast",
        "forecast_rain_probability",
        errors,
        minimum=0,
        maximum=100,
    )

    _parse_date(tables["price_daily"]["date"], "price_daily.date")
    _parse_date(tables["regional_shipment_monthly"]["shipment_month"], "shipment_month")
    _parse_date(tables["regional_shipment_monthly"]["shipment_available_at"], "shipment_available_at", utc=True)
    _parse_date(tables["regional_weather_daily"]["weather_date"], "weather_date")
    issued = _parse_date(tables["regional_weather_forecast"]["forecast_issued_at"], "forecast_issued_at", utc=True)
    valid = _parse_date(tables["regional_weather_forecast"]["forecast_valid_date"], "forecast_valid_date")
    issued_day = issued.dt.tz_convert("Asia/Seoul").dt.tz_localize(None).dt.normalize()
    horizon = (valid.dt.normalize() - issued_day).dt.days
    invalid_horizon = int((~horizon.between(1, 7)).sum())
    if invalid_horizon:
        errors.append(f"regional_weather_forecast: D+1~D+7 밖의 행 {invalid_horizon}건")

    short_mask = horizon.between(1, 3)
    medium_mask = horizon.between(4, 7)

    forecast_structure = forecast.assign(
        _issued=issued,
        _as_of_date=issued_day,
        _horizon=horizon,
        _region_code=pd.to_numeric(forecast["region_code"], errors="coerce"),
    )
    latest_as_of_date = forecast_structure["_as_of_date"].max()
    latest_forecast = (
        forecast_structure.loc[forecast_structure["_as_of_date"].eq(latest_as_of_date)]
        .sort_values("_issued")
        .drop_duplicates(["_horizon", "_region_code"], keep="last")
    )
    for expected_horizon in range(1, 8):
        actual_codes = set(
            latest_forecast.loc[latest_forecast["_horizon"].eq(expected_horizon), "_region_code"]
            .dropna()
            .astype(int)
        )
        if actual_codes != expected_region_codes:
            errors.append(
                f"regional_weather_forecast: 최신 기준일 {latest_as_of_date:%Y-%m-%d} D+{expected_horizon} "
                f"지역 불완전, 누락={sorted(expected_region_codes - actual_codes)}, "
                f"추가={sorted(actual_codes - expected_region_codes)}"
            )
    for column in ("forecast_avg_temp", "forecast_rainfall"):
        missing = int(forecast.loc[short_mask, column].isna().sum())
        if missing:
            warnings.append(f"D+1~D+3 {column} 결측 {missing}건")
    medium_probability_missing = int(forecast.loc[medium_mask, "forecast_rain_probability"].isna().sum())
    if medium_probability_missing:
        warnings.append(
            f"D+4~D+7 forecast_rain_probability 결측 {medium_probability_missing}건. 중기예보 강수확률을 확인하세요."
        )
    unexpected_short_probability = int(forecast.loc[short_mask, "forecast_rain_probability"].notna().sum())
    if unexpected_short_probability:
        warnings.append(f"D+1~D+3 강수확률 {unexpected_short_probability}건은 단기예보 피처에서 제외됩니다.")
    unexpected_medium_short_fields = int(
        forecast.loc[medium_mask, ["forecast_avg_temp", "forecast_rainfall"]].notna().sum().sum()
    )
    if unexpected_medium_short_fields:
        warnings.append(
            f"D+4~D+7 평균기온·강수량 {unexpected_medium_short_fields}건은 중기예보 피처에서 제외됩니다."
        )

    target_missing = int(pd.to_numeric(tables["price_daily"]["retail_price_mean"], errors="coerce").isna().sum())
    if target_missing:
        warnings.append(f"retail_price_mean 결측 {target_missing}행은 학습 타깃에서 제외됩니다.")
    if "shipment_data_status" in tables["regional_shipment_monthly"].columns:
        unusable = ~tables["regional_shipment_monthly"]["shipment_data_status"].fillna("MISSING").isin(
            USABLE_SHIPMENT_STATUSES
        )
        if unusable.any():
            warnings.append(f"사용 불가 출하량 {int(unusable.sum())}행은 가중치 계산에서 제외됩니다.")

    if errors:
        raise BundleValidationError(" | ".join(errors))
    return {
        "status": "PASS_WITH_WARNINGS" if warnings else "PASS",
        "warnings": warnings,
        "datasets": datasets,
    }
