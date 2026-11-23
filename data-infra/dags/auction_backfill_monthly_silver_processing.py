"""완료된 월별 HDFS 경매 Bronze를 검증된 Enriched Silver로 변환한다."""

import json
import os
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath

import pendulum
from airflow.sdk import Param, dag, get_current_context, task

from mvp_pipeline.hdfs_storage import matches_manifest_destination

AIRFLOW_ROOT = Path("/opt/airflow")
SPARK_JOB_ROOT = AIRFLOW_ROOT / "spark-jobs"
RUNTIME_QUALITY_ROOT = AIRFLOW_ROOT / "data" / "runtime" / "quality"
ITEM_MASTER = AIRFLOW_ROOT / "config" / "operational_item_scope.csv"
COLLECTION_SCOPE = AIRFLOW_ROOT / "config" / "auction_collection_scope.csv"
SEOUL_TIMEZONE = "Asia/Seoul"
EXPECTED_MARKET_COUNT = 33
EXPECTED_REGION_COUNT = 16
MONTH_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def hdfs_root():
    return os.getenv("HDFS_ROOT", "/nongdam/dev").rstrip("/")


def hdfs_uri(path):
    rpc_url = os.getenv("HDFS_RPC_URL", "hdfs://namenode:9000").rstrip("/")
    return f"{rpc_url}{PurePosixPath(path)}"


def validate_month(value):
    value = str(value).strip()
    if not MONTH_PATTERN.fullmatch(value):
        raise ValueError("run_month는 YYYY-MM 형식이어야 합니다.")
    return value


def resolve_run_month(params, dag_run_conf=None):
    """수동 실행과 Coordinator 실행에서 전달된 처리 월을 동일하게 해석한다."""
    dag_run_conf = dag_run_conf or {}
    return validate_month(dag_run_conf.get("run_month") or params.get("run_month", ""))


def month_paths(run_month, root=None):
    month = validate_month(run_month)
    year, month_number = month.split("-")
    root = (root or hdfs_root()).rstrip("/")
    reference_root = f"{root}/reference/domain/auction"
    return {
        "run_month": month,
        "bronze_path": (
            f"{root}/bronze/auction/year={year}/month={month_number}/backfill/"
            "format=collection_v1"
        ),
        "base_silver_path": (
            f"{root}/silver/auction_base/year={year}/month={month_number}/backfill"
        ),
        "final_silver_path": (
            f"{root}/silver/auction_trades/year={year}/month={month_number}/backfill"
        ),
        "origin_mapping_path": f"{reference_root}/origin_region_mapping.csv",
        "variety_eligibility_path": (
            f"{reference_root}/auction_variety_eligibility.csv"
        ),
        "item_master_path": f"{root}/reference/config/operational_item_scope.csv",
        "region_master_path": f"{root}/reference/config/region_master.csv",
        "silver_quality_path": (
            f"{root}/quality/silver/auction_backfill/year={year}/month={month_number}"
        ),
        "silver_report_path": str(
            RUNTIME_QUALITY_ROOT
            / "silver"
            / "auction_backfill"
            / f"year={year}"
            / f"month={month_number}"
            / "validation.json"
        ),
        "gold_path": (
            f"{root}/gold/regional_shipment_monthly/"
            f"year={year}/month={month_number}/backfill"
        ),
        "gold_quality_path": (
            f"{root}/quality/gold/regional_shipment_monthly/"
            f"year={year}/month={month_number}"
        ),
        "gold_report_path": str(
            RUNTIME_QUALITY_ROOT
            / "gold"
            / "regional_shipment_monthly"
            / f"year={year}"
            / f"month={month_number}"
            / "validation.json"
        ),
    }


def restore_month_paths(values, root=None):
    """단계 간 완료 정보에서 후속 처리에 필요한 월별 경로를 복원한다."""
    run_month = values.get("run_month")
    if not run_month:
        raise ValueError("월별 처리 경로를 복원하려면 run_month가 필요합니다.")
    return {**month_paths(run_month, root=root), **values}


def spark_submit_command(script_name, arguments):
    command = [
        shutil.which("spark-submit") or "spark-submit",
        "--master",
        os.getenv("SPARK_MASTER_URL", "spark://spark-master:7077"),
        "--deploy-mode",
        "client",
        "--driver-memory",
        os.getenv("SPARK_DRIVER_MEMORY", "1g"),
        "--executor-memory",
        os.getenv("SPARK_EXECUTOR_MEMORY", "1g"),
        "--executor-cores",
        os.getenv("SPARK_EXECUTOR_CORES", "1"),
        "--conf",
        f"spark.cores.max={os.getenv('SPARK_CORES_MAX', '3')}",
        "--conf",
        os.getenv("AUCTION_BACKFILL_SHUFFLE_CONF", "spark.sql.shuffle.partitions=16"),
        "--conf",
        f"spark.hadoop.fs.defaultFS={os.getenv('HDFS_RPC_URL', 'hdfs://namenode:9000')}",
        "--conf",
        f"spark.hadoop.dfs.replication={os.getenv('HDFS_REPLICATION', '2')}",
    ]
    master = os.getenv("SPARK_MASTER_URL", "spark://spark-master:7077")
    if not master.startswith("local"):
        command.extend(
            [
                "--conf",
                f"spark.driver.host={os.getenv('SPARK_DRIVER_HOST', 'airflow-scheduler')}",
                "--conf",
                "spark.driver.bindAddress=0.0.0.0",
            ]
        )
    command.append(str(SPARK_JOB_ROOT / script_name))
    command.extend(map(str, arguments))
    return command


def run_spark_job(script_name, *arguments):
    subprocess.run(
        spark_submit_command(script_name, arguments),
        cwd=AIRFLOW_ROOT,
        check=True,
    )


def validate_bronze_manifest(
    manifest,
    expected_path,
    expected_market_count=33,
    expected_collection_count=None,
    expected_collection_codes=None,
):
    if not matches_manifest_destination(manifest.get("destination"), expected_path):
        raise RuntimeError("월별 경매 Bronze manifest 목적지가 처리 경로와 다릅니다.")
    files = manifest.get("files") or []
    if manifest.get("file_count") != len(files):
        raise RuntimeError(
            "월별 경매 Bronze manifest 파일 수와 파일 목록이 다릅니다: "
            f"file_count={manifest.get('file_count')}, files={len(files)}"
        )
    partition_keys = {
        (
            PurePosixPath(row.get("hdfs_path", "")).parent.name,
            PurePosixPath(row.get("hdfs_path", "")).stem,
        )
        for row in files
        if PurePosixPath(row.get("hdfs_path", "")).name.startswith("item=")
        and PurePosixPath(row.get("hdfs_path", "")).suffix == ".json"
        and PurePosixPath(row.get("hdfs_path", "")).parent.name.startswith("market=")
    }
    if len(partition_keys) != len(files):
        raise RuntimeError(
            "월별 경매 Bronze에 중복되거나 잘못된 시장×수집분류 파일이 있습니다."
        )
    market_codes = {market.removeprefix("market=") for market, _ in partition_keys}
    collection_codes = {
        collection.removeprefix("item=") for _, collection in partition_keys
    }
    if len(market_codes) != expected_market_count:
        raise RuntimeError(
            "월별 경매 Bronze 시장 수가 계약과 다릅니다: "
            f"expected={expected_market_count}, actual={len(market_codes)}"
        )
    if expected_collection_codes is not None:
        missing_codes = sorted(set(expected_collection_codes) - collection_codes)
        if missing_codes:
            raise RuntimeError(
                "월별 경매 Bronze에 활성 수집분류가 누락됐습니다: "
                + ", ".join(missing_codes)
            )
    elif expected_collection_count is not None and (
        len(collection_codes) != expected_collection_count
    ):
        raise RuntimeError(
            "월별 경매 Bronze 수집분류 수가 계약과 다릅니다: "
            f"expected={expected_collection_count}, actual={len(collection_codes)}"
        )
    expected_partition_keys = {
        (f"market={market}", f"item={collection}")
        for market in market_codes
        for collection in collection_codes
    }
    if partition_keys != expected_partition_keys:
        raise RuntimeError("월별 경매 Bronze 시장×수집분류 조합이 불완전합니다.")
    return {
        "bronze_file_count": len(files),
        "bronze_total_bytes": manifest.get("total_bytes", 0),
    }


@dag(
    dag_id="nongdam_auction_backfill_monthly_silver_processing",
    description="완료된 월별 활성 품목 경매 Bronze를 HDFS Enriched Silver로 변환",
    schedule=None,
    start_date=pendulum.datetime(2026, 9, 1, tz=SEOUL_TIMEZONE),
    catchup=False,
    max_active_runs=1,
    max_active_tasks=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=20)},
    params={
        "run_month": Param(
            "",
            type="string",
            pattern=r"^$|^\d{4}-(0[1-9]|1[0-2])$",
            description="처리할 완성 월 YYYY-MM",
        )
    },
    tags=["nongdam", "backfill", "auction", "silver", "spark"],
)
def auction_backfill_monthly_silver_processing():
    @task
    def resolve_paths():
        context = get_current_context()
        dag_run = context.get("dag_run")
        dag_run_conf = getattr(dag_run, "conf", None) if dag_run else None
        return month_paths(resolve_run_month(context["params"], dag_run_conf))

    @task
    def validate_inputs(paths):
        from mvp_pipeline.hdfs_storage import WebHdfsClient, hdfs_settings_from_env
        from mvp_pipeline.reference_data import (
            load_auction_collection_scope,
            load_operational_item_scope,
        )

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        manifest_path = f"{paths['bronze_path']}/_upload_manifest.json"
        manifest = json.loads(client.open_bytes(manifest_path).decode("utf-8"))
        active_items = load_operational_item_scope(ITEM_MASTER)
        active_collections = load_auction_collection_scope(
            COLLECTION_SCOPE,
            item_scope_path=ITEM_MASTER,
        )
        metrics = validate_bronze_manifest(
            manifest,
            paths["bronze_path"],
            EXPECTED_MARKET_COUNT,
            expected_collection_codes={
                row["collection_code"] for row in active_collections
            },
        )
        for name in (
            "origin_mapping_path",
            "variety_eligibility_path",
            "item_master_path",
            "region_master_path",
        ):
            if not client.open_bytes(paths[name]):
                raise RuntimeError(
                    f"경매 Silver·Gold 기준정보가 비었습니다: {paths[name]}"
                )
        return {
            **paths,
            **metrics,
            "expected_item_count": len(active_items),
        }

    @task
    def build_and_validate(paths):
        run_spark_job(
            "build_auction_silver.py",
            "--input",
            hdfs_uri(paths["bronze_path"]),
            "--output",
            hdfs_uri(paths["base_silver_path"]),
            "--mode",
            "overwrite",
            "--storage-level",
            "DISK_ONLY",
        )
        run_spark_job(
            "build_auction_enriched_silver.py",
            "--input",
            hdfs_uri(paths["base_silver_path"]),
            "--origin-mapping",
            hdfs_uri(paths["origin_mapping_path"]),
            "--variety-eligibility",
            hdfs_uri(paths["variety_eligibility_path"]),
            "--output",
            hdfs_uri(paths["final_silver_path"]),
            "--mode",
            "overwrite",
        )
        report_path = Path(paths["silver_report_path"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        run_spark_job(
            "validate_auction_enriched_silver.py",
            "--input",
            hdfs_uri(paths["final_silver_path"]),
            "--report",
            report_path,
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if any(report.get("validation_errors", {}).values()):
            raise RuntimeError("월별 경매 Enriched Silver 품질검증에 실패했습니다.")
        return {**paths, "silver_report": report}

    @task
    def finalize_silver(paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
            publish_path,
        )

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        quality_manifest = publish_path(
            paths["silver_report_path"],
            paths["silver_quality_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
        )
        report = paths["silver_report"]
        completion = {
            "status": "PASS",
            "schema_version": "auction_backfill_silver_pipeline_manifest_v1",
            "run_month": paths["run_month"],
            "bronze_path": paths["bronze_path"],
            "bronze_file_count": paths["bronze_file_count"],
            "bronze_total_bytes": paths["bronze_total_bytes"],
            "expected_item_count": paths["expected_item_count"],
            "base_silver_path": paths["base_silver_path"],
            "final_silver_path": paths["final_silver_path"],
            "row_count": report["row_count"],
            "eligible_row_count": report["eligible_row_count"],
            "unknown_variety_count": report["unknown_variety_count"],
            "quality_path": quality_manifest["destination"],
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        client.create_bytes(
            f"{paths['final_silver_path']}/_pipeline_manifest.json",
            json.dumps(completion, ensure_ascii=False, indent=2).encode("utf-8"),
            overwrite=True,
        )
        return completion

    @task
    def build_and_validate_gold(paths):
        paths = restore_month_paths(paths)
        report_path = Path(paths["gold_report_path"])
        report_path.parent.mkdir(parents=True, exist_ok=True)
        run_spark_job(
            "build_regional_shipment_monthly_gold.py",
            "--input",
            hdfs_uri(paths["final_silver_path"]),
            "--item-master",
            hdfs_uri(paths["item_master_path"]),
            "--region-master",
            hdfs_uri(paths["region_master_path"]),
            "--output",
            hdfs_uri(paths["gold_path"]),
            "--report",
            report_path,
            "--source-partitions-complete",
            "--source-partition-count",
            paths["bronze_file_count"],
            "--expected-source-partitions",
            paths["bronze_file_count"],
            "--mode",
            "overwrite",
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if any(report.get("validation_errors", {}).values()):
            raise RuntimeError("월별 지역 출하량 Gold 계약 검증에 실패했습니다.")
        if not report.get("source_collection_complete"):
            raise RuntimeError("완료된 Bronze가 Gold에서 불완전 수집으로 판정됐습니다.")
        if report.get("month_count") != 1:
            raise RuntimeError("월별 Gold 출력에는 정확히 한 달만 있어야 합니다.")
        if report.get("item_count") != paths["expected_item_count"]:
            raise RuntimeError("월별 Gold 품목 수가 운영 품목 계약과 다릅니다.")
        if report.get("region_count") != EXPECTED_REGION_COUNT:
            raise RuntimeError("월별 Gold 지역 수가 16개 지역 계약과 다릅니다.")
        expected_rows = paths["expected_item_count"] * EXPECTED_REGION_COUNT
        if report.get("gold_row_count") != expected_rows:
            raise RuntimeError(
                "월별 Gold 행 수가 품목×지역 계약과 다릅니다: "
                f"expected={expected_rows}, actual={report.get('gold_row_count')}"
            )
        return {**paths, "gold_report": report}

    @task
    def finalize_gold(paths):
        from mvp_pipeline.hdfs_storage import (
            WebHdfsClient,
            hdfs_settings_from_env,
            publish_path,
        )

        settings = hdfs_settings_from_env()
        client = WebHdfsClient(settings["base_url"], user=settings["user"])
        quality_manifest = publish_path(
            paths["gold_report_path"],
            paths["gold_quality_path"],
            client=client,
            hdfs_root=settings["hdfs_root"],
        )
        report = paths["gold_report"]
        completion = {
            "status": report["status"],
            "schema_version": "auction_backfill_shipment_gold_pipeline_manifest_v1",
            "run_month": paths["run_month"],
            "source_silver_path": paths["final_silver_path"],
            "gold_path": paths["gold_path"],
            "gold_row_count": report["gold_row_count"],
            "item_count": report["item_count"],
            "region_count": report["region_count"],
            "incomplete_item_month_count": report["incomplete_item_month_count"],
            "shipment_gold_version": report["shipment_gold_version"],
            "quality_path": quality_manifest["destination"],
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        client.create_bytes(
            f"{paths['gold_path']}/_pipeline_manifest.json",
            json.dumps(completion, ensure_ascii=False, indent=2).encode("utf-8"),
            overwrite=True,
        )
        return completion

    paths = resolve_paths()
    checked = validate_inputs(paths)
    built = build_and_validate(checked)
    silver_complete = finalize_silver(built)
    gold = build_and_validate_gold(silver_complete)
    finalize_gold(gold)


auction_backfill_monthly_silver_processing()
