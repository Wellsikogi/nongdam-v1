"""Git으로 배포한 기준 CSV를 검증한 뒤 HDFS reference에 발행한다."""

import os
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.sdk import dag, task

AIRFLOW_ROOT = Path("/opt/airflow")
CONFIG_ROOT = AIRFLOW_ROOT / "config"
REFERENCE_ROOT = AIRFLOW_ROOT / "reference"
SEOUL_TIMEZONE = "Asia/Seoul"
CONFIG_REFERENCE_FILES = (
    "auction_collection_scope.csv",
    "auction_market_master.csv",
    "auction_variety_policy.csv",
    "item_source_mapping.csv",
    "operational_item_scope.csv",
    # 데이터 서버가 예측을 백엔드로 넘길 때 쓰는 item_code → product_code 기준표
    "service_product_mapping.csv",
    "region_master.csv",
)
DOMAIN_REFERENCE_FILES = (
    "asos_station_region_mapping.csv",
    "asos_station_selection.csv",
    "forecast_grid_mapping.csv",
    "mid_forecast_region_mapping.csv",
)
AUCTION_DOMAIN_REFERENCE_FILES = (
    "origin_region_mapping.csv",
    "auction_variety_eligibility.csv",
)
OPERATIONAL_PRICE_DOMAIN_REFERENCE_FILES = (
    "price_city_master.csv",
    "price_variety_mapping.csv",
    "price_variety_exclusion.csv",
    "wholesale_market_mapping.csv",
    "wholesale_market_exclusion.csv",
    "price_piece_weight_policy.csv",
)


def hdfs_root():
    return os.getenv("HDFS_ROOT", "/nongdam/dev").rstrip("/")


def validate_region_master_rows(region_rows):
    if len(region_rows) != 16:
        raise RuntimeError("지역 기준표는 정확히 16개 지역이어야 합니다.")
    try:
        region_codes = [int(row["region_code"]) for row in region_rows]
    except (KeyError, TypeError, ValueError) as error:
        raise RuntimeError("지역 기준표 코드가 올바른 정수가 아닙니다.") from error
    if sorted(region_codes) != list(range(1, 17)):
        raise RuntimeError("지역 기준표 코드는 중복 없이 1~16이어야 합니다.")
    if any(not row.get("region_name", "").strip() for row in region_rows):
        raise RuntimeError("지역 기준표에 빈 지역명이 있습니다.")
    return len(region_rows)


@dag(
    dag_id="nongdam_publish_reference_data",
    description="Git 기준 CSV 검증 및 HDFS reference 적재",
    schedule=None,
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    tags=["nongdam", "reference", "manual"],
)
def publish_reference_data():
    @task
    def validate_scope():
        from types import SimpleNamespace

        from mvp_pipeline.price_piece_weight_policy import read_policy
        from mvp_pipeline.reference_data import (
            load_auction_collection_scope,
            load_auction_market_master,
            load_auction_variety_policy,
            load_operational_item_scope,
            read_csv_rows,
        )
        from mvp_pipeline.validate_operational_price_references import (
            validate as validate_price_references,
        )

        item_config = CONFIG_ROOT / "operational_item_scope.csv"
        items = load_operational_item_scope(item_config)
        collections = load_auction_collection_scope(
            CONFIG_ROOT / "auction_collection_scope.csv",
            item_scope_path=item_config,
        )
        markets = load_auction_market_master(CONFIG_ROOT / "auction_market_master.csv")
        policies = load_auction_variety_policy(
            CONFIG_ROOT / "auction_variety_policy.csv",
            collection_scope_path=CONFIG_ROOT / "auction_collection_scope.csv",
            item_scope_path=item_config,
        )
        region_rows = read_csv_rows(CONFIG_ROOT / "region_master.csv")
        region_count = validate_region_master_rows(region_rows)
        price_report = validate_price_references(
            SimpleNamespace(
                operational_items=item_config,
                reference_root=REFERENCE_ROOT / "operational_price",
                auction_varieties=(REFERENCE_ROOT / "auction_variety_eligibility.csv"),
                auction_markets=CONFIG_ROOT / "auction_market_master.csv",
                report=(
                    AIRFLOW_ROOT
                    / "data/runtime/quality/reference/operational_price.json"
                ),
            )
        )
        if price_report["status"] != "PASS":
            raise RuntimeError("활성 운영 품목 가격 기준표 검증에 실패했습니다.")
        piece_weight_rows = read_policy(
            REFERENCE_ROOT / "operational_price" / "price_piece_weight_policy.csv"
        )
        return {
            "active_item_count": len(items),
            "active_auction_collection_count": len(collections),
            "active_market_count": len(markets),
            "region_count": region_count,
            "auction_variety_policy_count": len(policies),
            "operational_price_mapping_count": price_report["mapping_row_count"],
            "operational_price_exclusion_count": price_report["exclusion_row_count"],
            "price_piece_weight_row_count": len(piece_weight_rows),
        }

    @task
    def publish_directory(source, destination, include_names):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
            publish_path,
        )

        source_path = Path(source)
        missing_names = [
            name for name in include_names if not (source_path / name).is_file()
        ]
        if missing_names:
            raise RuntimeError(
                f"HDFS reference 발행에 필요한 파일이 없습니다: {missing_names}"
            )

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        manifest = publish_path(
            source,
            destination,
            client=client,
            hdfs_root=settings["hdfs_root"],
            include_names=include_names,
        )
        return {
            "destination": manifest["destination"],
            "file_count": manifest["file_count"],
            "total_bytes": manifest["total_bytes"],
        }

    validated = validate_scope()
    config_upload = publish_directory.override(task_id="publish_config_reference")(
        str(CONFIG_ROOT),
        f"{hdfs_root()}/reference/config",
        CONFIG_REFERENCE_FILES,
    )
    domain_upload = publish_directory.override(task_id="publish_domain_reference")(
        str(REFERENCE_ROOT),
        f"{hdfs_root()}/reference/domain",
        DOMAIN_REFERENCE_FILES,
    )
    auction_domain_upload = publish_directory.override(
        task_id="publish_auction_domain_reference"
    )(
        str(REFERENCE_ROOT),
        f"{hdfs_root()}/reference/domain/auction",
        AUCTION_DOMAIN_REFERENCE_FILES,
    )
    price_domain_upload = publish_directory.override(
        task_id="publish_price_domain_reference"
    )(
        str(REFERENCE_ROOT / "operational_price"),
        f"{hdfs_root()}/reference/domain/operational_price",
        OPERATIONAL_PRICE_DOMAIN_REFERENCE_FILES,
    )
    validated >> [
        config_upload,
        domain_upload,
        auction_domain_upload,
        price_domain_upload,
    ]


publish_reference_data()
