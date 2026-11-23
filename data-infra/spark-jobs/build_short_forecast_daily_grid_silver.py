"""단기예보 전국 격자 Bronze를 97개 고정 격자의 일별 Silver로 변환한다."""

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import ArrayType, DoubleType
from pyspark.sql.window import Window

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mvp_pipeline.contracts import (  # noqa: E402
    CONTRACT_VERSION,
    FORECAST_GRID_MAPPING_VERSION,
    SHORT_FORECAST_BRONZE_VERSION,
    SHORT_FORECAST_SILVER_VERSION,
)
from mvp_pipeline.short_forecast_bronze_inputs import (  # noqa: E402
    load_bronze_inputs,
)
from mvp_pipeline.short_forecast_grid import (  # noqa: E402
    extract_selected_grid_values,
)

EXPECTED_ARTIFACTS_PER_DAY = 50
EXPECTED_TMP_HOURS = 24
EXPECTED_PCP_HOURS = 24
EXPECTED_TMN_COUNT = 1
EXPECTED_TMX_COUNT = 1

OUTPUT_FIELDS = (
    "forecast_issued_at",
    "forecast_issue_year",
    "forecast_valid_date",
    "horizon_day",
    "region_code",
    "region_name",
    "nx",
    "ny",
    "grid_flat_index",
    "forecast_avg_temp",
    "forecast_min_temp",
    "forecast_max_temp",
    "forecast_rainfall",
    "valid_tmp_hour_count",
    "valid_pcp_hour_count",
    "valid_tmn_count",
    "valid_tmx_count",
    "source_artifact_count",
    "grid_quality_status",
    "forecast_grid_mapping_version",
    "short_forecast_bronze_version",
    "short_forecast_silver_version",
    "data_contract_version",
)


def parse_args():
    parser = argparse.ArgumentParser(
        description="단기예보 전국 격자를 97개 고정 격자의 일별 Silver로 변환"
    )
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument(
        "--input",
        action="append",
        help="단기예보 격자 Bronze 루트. 여러 경로는 반복 지정",
    )
    input_group.add_argument(
        "--input-report",
        help="팀 Bronze 통합 검증 PASS 보고서 JSON",
    )
    parser.add_argument("--grid-mapping", required=True, help="97개 고정 격자 CSV")
    parser.add_argument("--start-date", required=True, help="발표 시작일 YYYY-MM-DD")
    parser.add_argument("--end-date", required=True, help="발표 종료일 YYYY-MM-DD")
    parser.add_argument(
        "--expected-horizons",
        nargs="+",
        type=int,
        choices=(1, 2, 3),
        default=[1, 2, 3],
        help="이번 Silver 입력에 반드시 있어야 할 예보일. 기본값: 1 2 3",
    )
    parser.add_argument("--output", required=True, help="Silver Parquet 경로")
    parser.add_argument("--report", required=True, help="품질보고서 JSON 경로")
    parser.add_argument(
        "--issue-hour",
        type=int,
        choices=(2, 5, 8, 11, 14, 17, 20, 23),
        help=(
            "여러 발표시각이 같은 Bronze 루트에 있을 때 사용할 발표시각. "
            "생략하면 입력 경로에 포함된 모든 발표시각을 처리합니다."
        ),
    )
    parser.add_argument("--mode", choices=("overwrite", "append"), default="overwrite")
    return parser.parse_args()


def write_report(path, report):
    report_path = Path(path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def expand_local_issue_inputs(input_paths, start_date, end_date, issue_hour):
    """Expand one local Bronze root to exact issue directories.

    Spark's recursive binary reader otherwise lists every 08/23-hour file before
    applying the date/hour filter, which dominates short-range and backfill runs.
    HDFS URIs and already issue-scoped paths are left unchanged.
    """
    if issue_hour is None or len(input_paths) != 1:
        return input_paths
    root_text = input_paths[0]
    if "://" in root_text or re.search(r"issue=\d{10}$", root_text.rstrip("/\\")):
        return input_paths

    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    root = Path(root_text)
    selected = []
    missing = []
    current = start
    while current <= end:
        issue_path = root / f"issue={current:%Y%m%d}{issue_hour:02d}"
        if issue_path.is_dir():
            selected.append(str(issue_path))
        else:
            missing.append(str(issue_path))
        current += timedelta(days=1)
    if missing:
        raise RuntimeError(
            "발표시각별 단기예보 Bronze 디렉터리가 없습니다: "
            f"count={len(missing)}, samples={missing[:10]}"
        )
    return selected


def load_grid_mapping(spark, path):
    mapping = spark.read.option("header", "true").option("encoding", "UTF-8").csv(path)
    rows = [row.asDict(recursive=True) for row in mapping.collect()]
    required = {
        "region_code",
        "region_name",
        "nx",
        "ny",
        "grid_flat_index",
        "forecast_grid_mapping_version",
    }
    header = set(rows[0]) if rows else set()
    missing = sorted(required - header)
    if missing:
        raise RuntimeError(f"단기예보 격자 매핑 필수 컬럼이 없습니다: {missing}")
    versions = {row["forecast_grid_mapping_version"].strip() for row in rows}
    if versions != {FORECAST_GRID_MAPPING_VERSION}:
        raise RuntimeError(f"단기예보 격자 매핑 버전이 다릅니다: {sorted(versions)}")
    normalized = [
        {
            "region_code": int(row["region_code"]),
            "region_name": row["region_name"].strip(),
            "nx": int(row["nx"]),
            "ny": int(row["ny"]),
            "grid_flat_index": int(row["grid_flat_index"]),
        }
        for row in rows
    ]
    keys = {(row["region_code"], row["grid_flat_index"]) for row in normalized}
    if len(keys) != len(normalized):
        raise RuntimeError("단기예보 격자 매핑에 중복 지역·격자가 있습니다.")
    return sorted(
        normalized, key=lambda row: (row["region_code"], row["grid_flat_index"])
    )


def build_artifact_values(
    bronze: DataFrame, grid_mapping: DataFrame, selected_indices
) -> DataFrame:
    extract_udf = F.udf(
        lambda content, variable: extract_selected_grid_values(
            content, selected_indices, variable
        ),
        ArrayType(DoubleType(), containsNull=True),
        useArrow=False,
    )
    parsed = (
        bronze.withColumn("issue_text", F.regexp_extract("path", r"issue=(\d{10})", 1))
        .withColumn(
            "valid_date_text", F.regexp_extract("path", r"valid_date=(\d{8})", 1)
        )
        .withColumn("valid_text", F.regexp_extract("path", r"tmef=(\d{10})", 1))
        .withColumn(
            "variable",
            F.regexp_extract("path", r"variable=(TMP|PCP|TMN|TMX)\.txt$", 1),
        )
        .filter(
            (F.length("issue_text") == 10)
            & (F.length("valid_text") == 10)
            & (F.length("variable") > 0)
        )
        .withColumn("forecast_issued_at", F.to_timestamp("issue_text", "yyyyMMddHH"))
        .withColumn("forecast_valid_at", F.to_timestamp("valid_text", "yyyyMMddHH"))
        .withColumn("forecast_valid_date", F.to_date("valid_date_text", "yyyyMMdd"))
        .withColumn(
            "horizon_day",
            F.datediff("forecast_valid_date", F.to_date("forecast_issued_at")),
        )
        .withColumn("selected_values", extract_udf("content", "variable"))
        .select(
            "forecast_issued_at",
            "forecast_valid_at",
            "forecast_valid_date",
            "horizon_day",
            "variable",
            F.posexplode("selected_values").alias("grid_position", "grid_value"),
        )
    )
    joined = parsed.join(F.broadcast(grid_mapping), "grid_position", "inner")
    valid_time_window = Window.partitionBy(
        "forecast_issued_at",
        "forecast_valid_at",
        "region_code",
        "grid_flat_index",
    )
    return joined.withColumn(
        "tmp_time_available",
        F.max(
            F.when(
                (F.col("variable") == "TMP") & F.col("grid_value").isNotNull(),
                F.lit(1),
            ).otherwise(F.lit(0))
        ).over(valid_time_window),
    )


def build_daily_grid_silver(artifact_values: DataFrame) -> DataFrame:
    keys = [
        "forecast_issued_at",
        "forecast_valid_date",
        "horizon_day",
        "region_code",
        "region_name",
        "nx",
        "ny",
        "grid_flat_index",
    ]
    daily = artifact_values.groupBy(*keys).agg(
        F.avg(F.when(F.col("variable") == "TMP", F.col("grid_value"))).alias(
            "raw_avg_temp"
        ),
        F.min(F.when(F.col("variable") == "TMN", F.col("grid_value"))).alias(
            "raw_min_temp"
        ),
        F.max(F.when(F.col("variable") == "TMX", F.col("grid_value"))).alias(
            "raw_max_temp"
        ),
        F.sum(F.when(F.col("variable") == "PCP", F.col("grid_value"))).alias(
            "raw_rainfall"
        ),
        F.count(F.when(F.col("variable") == "TMP", F.col("grid_value"))).alias(
            "valid_tmp_hour_count"
        ),
        F.count(
            F.when(
                (F.col("variable") == "PCP") & (F.col("tmp_time_available") == 1),
                F.col("grid_value"),
            )
        ).alias("valid_pcp_hour_count"),
        F.count(F.when(F.col("variable") == "TMN", F.col("grid_value"))).alias(
            "valid_tmn_count"
        ),
        F.count(F.when(F.col("variable") == "TMX", F.col("grid_value"))).alias(
            "valid_tmx_count"
        ),
        F.count(F.lit(1)).alias("source_artifact_count"),
    )
    tmp_complete = F.col("valid_tmp_hour_count") == EXPECTED_TMP_HOURS
    pcp_complete = F.col("valid_pcp_hour_count") == EXPECTED_PCP_HOURS
    tmn_complete = F.col("valid_tmn_count") == EXPECTED_TMN_COUNT
    tmx_complete = F.col("valid_tmx_count") == EXPECTED_TMX_COUNT
    artifacts_complete = F.col("source_artifact_count") == EXPECTED_ARTIFACTS_PER_DAY
    complete = (
        tmp_complete & pcp_complete & tmn_complete & tmx_complete & artifacts_complete
    )
    invalid_min_max_order = (
        tmn_complete & tmx_complete & ~(F.col("raw_min_temp") <= F.col("raw_max_temp"))
    )
    invalid_avg_order = (
        tmp_complete
        & tmn_complete
        & tmx_complete
        & ~(
            (F.col("raw_min_temp") <= F.col("raw_avg_temp"))
            & (F.col("raw_avg_temp") <= F.col("raw_max_temp"))
        )
    )
    invalid_temperature_order = invalid_min_max_order | invalid_avg_order
    return (
        daily.withColumn("forecast_issue_year", F.year("forecast_issued_at"))
        .withColumn(
            "forecast_avg_temp",
            F.when(tmp_complete & ~invalid_avg_order, F.col("raw_avg_temp")).otherwise(
                F.lit(None).cast("double")
            ),
        )
        .withColumn(
            "forecast_min_temp",
            F.when(
                tmn_complete & ~invalid_min_max_order, F.col("raw_min_temp")
            ).otherwise(F.lit(None).cast("double")),
        )
        .withColumn(
            "forecast_max_temp",
            F.when(
                tmx_complete & ~invalid_min_max_order, F.col("raw_max_temp")
            ).otherwise(F.lit(None).cast("double")),
        )
        .withColumn(
            "forecast_rainfall",
            F.when(pcp_complete, F.col("raw_rainfall")).otherwise(
                F.lit(None).cast("double")
            ),
        )
        .withColumn(
            "grid_quality_status",
            F.when(invalid_temperature_order, F.lit("INVALID_TEMPERATURE_ORDER"))
            .when(
                ~tmp_complete & ~pcp_complete & tmn_complete & tmx_complete,
                F.lit("PARTIAL_HOURLY_FORECAST"),
            )
            .when(~complete, F.lit("INCOMPLETE_GRID_DAY"))
            .otherwise(F.lit("COMPLETE")),
        )
        .withColumn(
            "forecast_grid_mapping_version", F.lit(FORECAST_GRID_MAPPING_VERSION)
        )
        .withColumn(
            "short_forecast_bronze_version", F.lit(SHORT_FORECAST_BRONZE_VERSION)
        )
        .withColumn(
            "short_forecast_silver_version", F.lit(SHORT_FORECAST_SILVER_VERSION)
        )
        .withColumn("data_contract_version", F.lit(CONTRACT_VERSION))
        .select(*OUTPUT_FIELDS)
    )


def duplicate_key_count(dataframe):
    return (
        dataframe.groupBy(
            "forecast_issued_at",
            "forecast_valid_date",
            "region_code",
            "grid_flat_index",
        )
        .count()
        .filter(F.col("count") > 1)
        .count()
    )


def main():
    args = parse_args()
    expected_horizons = sorted(set(args.expected_horizons))
    input_paths, bronze_validation_report = load_bronze_inputs(
        args.input,
        args.input_report,
        args.start_date,
        args.end_date,
    )
    input_paths = expand_local_issue_inputs(
        input_paths,
        args.start_date,
        args.end_date,
        args.issue_hour,
    )
    spark = (
        SparkSession.builder.appName("build-short-forecast-daily-grid-silver")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    try:
        mapping_rows = load_grid_mapping(spark, args.grid_mapping)
        selected_indices = sorted({row["grid_flat_index"] for row in mapping_rows})
        grid_positions = {
            grid_flat_index: position
            for position, grid_flat_index in enumerate(selected_indices)
        }
        mapping_dataframe = spark.createDataFrame(
            [
                (
                    grid_positions[row["grid_flat_index"]],
                    row["region_code"],
                    row["region_name"],
                    row["nx"],
                    row["ny"],
                    row["grid_flat_index"],
                )
                for row in mapping_rows
            ],
            "grid_position int, region_code int, region_name string, "
            "nx int, ny int, grid_flat_index int",
        )
        bronze = (
            spark.read.format("binaryFile")
            .option("recursiveFileLookup", "true")
            .option("pathGlobFilter", "*.txt")
            .load(input_paths if len(input_paths) > 1 else input_paths[0])
            .withColumn(
                "issue_date",
                F.to_date(F.regexp_extract("path", r"issue=(\d{8})", 1), "yyyyMMdd"),
            )
            .withColumn(
                "valid_date",
                F.to_date(
                    F.regexp_extract("path", r"valid_date=(\d{8})", 1),
                    "yyyyMMdd",
                ),
            )
            .withColumn(
                "artifact_horizon_day",
                F.datediff(F.col("valid_date"), F.col("issue_date")),
            )
            .withColumn(
                "artifact_issue_hour",
                F.regexp_extract("path", r"issue=\d{8}(\d{2})", 1).cast("int"),
            )
            .filter(
                (F.col("issue_date") >= F.lit(args.start_date).cast("date"))
                & (F.col("issue_date") <= F.lit(args.end_date).cast("date"))
                & F.col("artifact_horizon_day").isin(*expected_horizons)
            )
        )
        if args.issue_hour is not None:
            bronze = bronze.filter(F.col("artifact_issue_hour") == args.issue_hour)
        input_artifact_count = bronze.count()
        artifact_values = build_artifact_values(
            bronze, mapping_dataframe, selected_indices
        )
        silver = build_daily_grid_silver(artifact_values).cache()

        issue_count = silver.select("forecast_issued_at").distinct().count()
        expected_row_count = issue_count * len(expected_horizons) * len(mapping_rows)
        row_count = silver.count()
        duplicate_count = duplicate_key_count(silver)
        invalid_horizon_count = silver.filter(
            ~F.col("horizon_day").isin(*expected_horizons)
        ).count()
        invalid_key_count = silver.filter(
            F.col("forecast_issued_at").isNull()
            | F.col("forecast_valid_date").isNull()
            | F.col("region_code").isNull()
            | F.col("grid_flat_index").isNull()
        ).count()
        quality_counts = {
            row["grid_quality_status"]: row["count"]
            for row in silver.groupBy("grid_quality_status").count().collect()
        }
        fatal_errors = {
            "input_artifact_count_mismatch": input_artifact_count
            != issue_count * EXPECTED_ARTIFACTS_PER_DAY * len(expected_horizons),
            "row_count_mismatch": row_count != expected_row_count,
            "duplicate_key_count": duplicate_count,
            "invalid_horizon_count": invalid_horizon_count,
            "invalid_key_count": invalid_key_count,
        }
        report = {
            "status": "FAIL" if any(fatal_errors.values()) else "PASS",
            "start_date": args.start_date,
            "end_date": args.end_date,
            "issue_count": issue_count,
            "expected_horizons": expected_horizons,
            "issue_hour": args.issue_hour,
            "input_artifact_count": input_artifact_count,
            "grid_mapping_count": len(mapping_rows),
            "expected_row_count": expected_row_count,
            "row_count": row_count,
            "quality_status_counts": quality_counts,
            "fatal_errors": fatal_errors,
            "forecast_grid_mapping_version": FORECAST_GRID_MAPPING_VERSION,
            "short_forecast_bronze_version": SHORT_FORECAST_BRONZE_VERSION,
            "short_forecast_silver_version": SHORT_FORECAST_SILVER_VERSION,
            "data_contract_version": CONTRACT_VERSION,
            "bronze_input_mode": (
                "validated_team_issue_paths"
                if bronze_validation_report is not None
                else "direct_roots"
            ),
            "bronze_input_path_count": len(input_paths),
            "bronze_validation_aggregate_sha256": (
                bronze_validation_report.get("aggregate_sha256")
                if bronze_validation_report is not None
                else None
            ),
        }
        write_report(args.report, report)
        if report["status"] != "PASS":
            raise RuntimeError(f"단기예보 Silver 검증 실패: {fatal_errors}")

        (
            silver.orderBy(
                "forecast_issued_at",
                "forecast_valid_date",
                "region_code",
                "grid_flat_index",
            )
            .write.mode(args.mode)
            .partitionBy("forecast_issue_year")
            .parquet(args.output)
        )
        print("단기예보 일별 격자 Silver")
        print("issues:", issue_count)
        print("input artifacts:", input_artifact_count)
        print("fixed grids:", len(mapping_rows))
        print("silver rows:", row_count)
        print("quality:", quality_counts)
        print("output:", args.output)
        print("report:", args.report)
        print("PASS: 단기예보 전국 격자를 97개 고정 격자의 일별 Silver로 변환했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
