"""HDFS Gold 를 CatBoost 예측기가 요구하는 입력 번들(CSV 6개)로 만든다.

예측기(catboost_price_forecaster)는 한 폴더 안에서 접두사로 파일을 찾는다.
  item_master* / region_master* / price_daily* /
  regional_shipment_monthly* / regional_weather_daily* / regional_weather_forecast*

Gold 의 컬럼명은 이미 예측기 계약과 1:1 이라 이름을 바꾸지 않는다. 이 모듈이
하는 일은 날짜·월 파티션으로 흩어진 Gold 를 한 장으로 합치고, 운영 품목으로
범위를 맞추는 것뿐이다.

품목 범위가 중요하다. 예측기는 모델 학습 품목과 입력 품목이 하나라도 다르면
추론을 거부한다(modeling.predict_with_model). 그 범위를 정하는 것이 item_master
이고, 기준은 config/operational_item_scope.csv 의 is_active 다. 참깨처럼 비활성
품목이 섞여 들어가면 그 자리에서 추론이 멈춘다.

Gold 전체가 11MB 수준이라 Spark 없이 pandas 로 읽는다.
"""

import argparse
import csv
import io
from pathlib import Path, PurePosixPath

import pandas as pd

from mvp_pipeline.common import clean, configure_utf8_stdio, now_seoul_iso, write_json
from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env

BUNDLE_ENCODING = "utf-8-sig"
COMPLETION_MARKERS = ("_SUCCESS", "_pipeline_manifest.json", "_upload_manifest.json")

# 백필과 일별 파티션은 같은 날짜를 두 번 담을 수 있다. 뒤에 읽은 값을 남긴다.
DEDUP_KEYS = {
    "price_daily": ("date", "item_code"),
    "regional_weather_daily": ("weather_date", "region_code"),
    "regional_weather_forecast": (
        "forecast_issued_at",
        "forecast_valid_date",
        "region_code",
    ),
    "regional_shipment_monthly": ("shipment_month", "item_code", "region_code"),
}

# 예측기가 각 표에서 반드시 찾는 컬럼. 없으면 번들을 쓰기 전에 멈춘다.
REQUIRED_COLUMNS = {
    "price_daily": ("date", "item_code", "retail_price_mean", "wholesale_price_mean"),
    "regional_weather_daily": (
        "weather_date",
        "region_code",
        "avg_temp",
        "min_temp",
        "max_temp",
        "rainfall_mean",
        "rainfall_max",
    ),
    "regional_weather_forecast": (
        "forecast_issued_at",
        "forecast_valid_date",
        "region_code",
        "forecast_avg_temp",
        "forecast_min_temp",
        "forecast_max_temp",
        "forecast_rainfall",
        "forecast_rain_probability",
    ),
    "regional_shipment_monthly": (
        "shipment_month",
        "item_code",
        "region_code",
        "shipment_qty_kg",
        "shipment_share",
        "shipment_available_at",
    ),
}


# ----------------------------------------------------------------------
# HDFS 읽기
# ----------------------------------------------------------------------
def list_child_directories(client, hdfs_dir, prefix=None):
    found = []
    for entry in client.list_status(hdfs_dir):
        if entry.get("type") != "DIRECTORY":
            continue
        name = entry.get("pathSuffix") or ""
        if prefix and not name.startswith(prefix):
            continue
        found.append(str(PurePosixPath(hdfs_dir) / name))
    return sorted(found)


def list_files(client, hdfs_dir, suffix):
    found = []
    for entry in client.list_status(hdfs_dir):
        name = entry.get("pathSuffix") or ""
        path = str(PurePosixPath(hdfs_dir) / name)
        if entry.get("type") == "DIRECTORY":
            found.extend(list_files(client, path, suffix))
            continue
        if name.lower().endswith(suffix):
            found.append(path)
    return sorted(found)


def has_completion_marker(client, hdfs_dir):
    names = {entry.get("pathSuffix") for entry in client.list_status(hdfs_dir)}
    return bool(names & set(COMPLETION_MARKERS))


def read_csv_file(client, hdfs_path):
    return pd.read_csv(
        io.BytesIO(client.open_bytes(hdfs_path)),
        encoding=BUNDLE_ENCODING,
        low_memory=False,
    )


def read_parquet_file(client, hdfs_path):
    return pd.read_parquet(io.BytesIO(client.open_bytes(hdfs_path)))


def collect_frames(client, directories, *, suffix, reader, require_marker, report):
    """여러 파티션 디렉터리를 읽어 한 장으로 합친다.

    완료 표시가 없는 디렉터리는 적재 중일 수 있으므로 건너뛰고 report 에 남긴다.
    조용히 빼면 기준일이 하루 밀린 채로 예측이 나가므로 반드시 기록한다.
    """
    frames = []
    for directory in directories:
        if require_marker and not has_completion_marker(client, directory):
            report["skipped_incomplete"].append(directory)
            continue
        paths = list_files(client, directory, suffix)
        if not paths:
            report["skipped_empty"].append(directory)
            continue
        for path in paths:
            frame = reader(client, path)
            if frame.empty:
                continue
            frames.append(frame)
            report["sources"].append(path)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


# ----------------------------------------------------------------------
# 표별 수집
# ----------------------------------------------------------------------
def collect_price_daily(client, hdfs_root, report):
    base = f"{hdfs_root}/gold/price_daily"
    directories = list_child_directories(client, f"{base}/backfill")
    directories += list_child_directories(client, base, prefix="date=")
    return collect_frames(
        client,
        directories,
        suffix=".csv",
        reader=read_csv_file,
        require_marker=False,
        report=report,
    )


def collect_regional_weather_daily(client, hdfs_root, report):
    directories = [f"{hdfs_root}/gold/weather/history/observed"]
    directories += list_child_directories(
        client, f"{hdfs_root}/gold/weather/observed", prefix="date="
    )
    return collect_frames(
        client,
        directories,
        suffix=".parquet",
        reader=read_parquet_file,
        require_marker=False,
        report=report,
    )


def collect_regional_weather_forecast(client, hdfs_root, report):
    directories = [f"{hdfs_root}/gold/weather/history/forecast"]
    directories += list_child_directories(
        client, f"{hdfs_root}/gold/weather/forecast", prefix="issue="
    )
    return collect_frames(
        client,
        directories,
        suffix=".parquet",
        reader=read_parquet_file,
        require_marker=False,
        report=report,
    )


def collect_regional_shipment_monthly(client, hdfs_root, report):
    base = f"{hdfs_root}/gold/regional_shipment_monthly"
    directories = []
    for year_dir in list_child_directories(client, base, prefix="year="):
        directories += list_child_directories(client, year_dir, prefix="month=")
    return collect_frames(
        client,
        directories,
        suffix=".parquet",
        reader=read_parquet_file,
        require_marker=False,
        report=report,
    )


# ----------------------------------------------------------------------
# 기준정보
# ----------------------------------------------------------------------
def read_active_items(item_scope_path):
    """운영 품목 기준표에서 활성 품목만 골라 item_master 를 만든다."""
    with Path(item_scope_path).open(encoding=BUNDLE_ENCODING) as file:
        rows = list(csv.DictReader(file))
    if not rows:
        raise RuntimeError(f"품목 기준표가 비어 있습니다: {item_scope_path}")

    items = []
    for row in rows:
        if clean(row.get("is_active")).lower() != "true":
            continue
        item_code = clean(row.get("item_code"))
        item_name = clean(row.get("item_name"))
        if not item_code or not item_name:
            raise RuntimeError(f"품목 기준표에 빈 값이 있습니다: {row}")
        items.append({"item_code": item_code, "item_name": item_name})
    if not items:
        raise RuntimeError(f"활성 품목이 하나도 없습니다: {item_scope_path}")
    return pd.DataFrame(items)


def read_region_master(region_master_path):
    frame = pd.read_csv(region_master_path, encoding=BUNDLE_ENCODING)
    missing = {"region_code", "region_name"} - set(frame.columns)
    if missing:
        raise RuntimeError(f"지역 기준표에 컬럼이 없습니다: {sorted(missing)}")
    return frame


# ----------------------------------------------------------------------
# 조립
# ----------------------------------------------------------------------
def require_columns(name, frame):
    if frame.empty:
        raise RuntimeError(
            f"{name}: Gold 에서 읽은 행이 없습니다. 선행 DAG 를 확인하세요."
        )
    missing = [
        column for column in REQUIRED_COLUMNS[name] if column not in frame.columns
    ]
    if missing:
        raise RuntimeError(f"{name}: 필수 컬럼이 없습니다 {missing}")


def deduplicate(name, frame):
    keys = [key for key in DEDUP_KEYS[name] if key in frame.columns]
    before = len(frame)
    frame = frame.drop_duplicates(subset=keys, keep="last").reset_index(drop=True)
    return frame, before - len(frame)


def resolve_base_date(forecast_frame):
    """예측 기준일은 시계가 아니라 데이터가 정한다.

    예측기는 예보 발표시각을 KST 로 바꿔 정규화한 값을 as_of_date 로 삼고,
    그중 가장 최신 날짜 하나만 추론에 쓴다(features.build_feature_sets).
    같은 규칙을 여기서도 계산해 호출자가 적재 경로와 기준일을 미리 알게 한다.
    """
    issued = pd.to_datetime(
        forecast_frame["forecast_issued_at"], errors="coerce", utc=True
    )
    latest = issued.max()
    if pd.isna(latest):
        raise RuntimeError("예보 Gold 에서 발표시각을 읽지 못했습니다.")
    return (
        latest.tz_convert("Asia/Seoul").tz_localize(None).normalize().date().isoformat()
    )


def build_bundle(client, *, hdfs_root, output_dir, item_scope_path, region_master_path):
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)

    report = {
        "schema_version": "ai_input_bundle_v1",
        "created_at": now_seoul_iso(),
        "hdfs_root": hdfs_root,
        "output_dir": str(output),
        "sources": [],
        "skipped_incomplete": [],
        "skipped_empty": [],
        "tables": {},
    }

    items = read_active_items(item_scope_path)
    regions = read_region_master(region_master_path)
    active_codes = set(items["item_code"])

    collectors = {
        "price_daily": collect_price_daily,
        "regional_weather_daily": collect_regional_weather_daily,
        "regional_weather_forecast": collect_regional_weather_forecast,
        "regional_shipment_monthly": collect_regional_shipment_monthly,
    }

    frames = {"item_master": items, "region_master": regions}
    for name, collector in collectors.items():
        frame = collector(client, hdfs_root, report)
        require_columns(name, frame)
        if "item_code" in frame.columns:
            # 비활성 품목이 섞이면 예측기가 학습 품목 불일치로 거부한다.
            frame = frame.loc[frame["item_code"].isin(active_codes)].copy()
        frame, removed = deduplicate(name, frame)
        frames[name] = frame
        report["tables"][name] = {
            "rows": int(len(frame)),
            "deduplicated_rows": int(removed),
        }

    report["tables"]["item_master"] = {"rows": int(len(items)), "deduplicated_rows": 0}
    report["tables"]["region_master"] = {
        "rows": int(len(regions)),
        "deduplicated_rows": 0,
    }
    report["item_codes"] = sorted(active_codes)

    for name, frame in frames.items():
        frame.to_csv(output / f"{name}.csv", index=False, encoding=BUNDLE_ENCODING)

    report["expected_base_date"] = resolve_base_date(
        frames["regional_weather_forecast"]
    )
    return report


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
def parse_args(argv=None):
    settings = hdfs_settings_from_env()
    parser = argparse.ArgumentParser(description="HDFS Gold 로 AI 입력 번들 생성")
    parser.add_argument("--output-dir", required=True, help="번들 CSV 를 쓸 로컬 폴더")
    parser.add_argument("--hdfs-root", default=settings["hdfs_root"])
    parser.add_argument("--hdfs-web-url", default=settings["base_url"])
    parser.add_argument("--hdfs-user", default=settings["user"])
    parser.add_argument(
        "--item-scope",
        default="/opt/airflow/config/operational_item_scope.csv",
        help="운영 품목 기준표. is_active 가 품목 범위를 정한다",
    )
    parser.add_argument(
        "--region-master",
        default="/opt/airflow/config/region_master.csv",
    )
    parser.add_argument("--status-report", help="번들 상태보고서 JSON 경로")
    return parser.parse_args(argv)


def main(argv=None):
    configure_utf8_stdio()
    args = parse_args(argv)
    client = WebHdfsClient(args.hdfs_web_url, user=args.hdfs_user)
    report = build_bundle(
        client,
        hdfs_root=args.hdfs_root.rstrip("/"),
        output_dir=args.output_dir,
        item_scope_path=args.item_scope,
        region_master_path=args.region_master,
    )
    if args.status_report:
        write_json(Path(args.status_report), report)
    print("번들 생성 완료: " + report["output_dir"])
    print("예상 기준일: " + report["expected_base_date"])
    for name, stats in sorted(report["tables"].items()):
        print(f"  {name}: {stats['rows']:,}행")
    if report["skipped_incomplete"]:
        print(f"완료 표시가 없어 건너뛴 파티션 {len(report['skipped_incomplete'])}개")
    return report


if __name__ == "__main__":
    main()
