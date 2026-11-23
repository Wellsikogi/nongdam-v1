"""ASOS 관측소별 Bronze JSON을 품질 플래그가 있는 Silver로 변환한다."""

import argparse
import json
import sys
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from mvp_pipeline.contracts import ASOS_SILVER_VERSION, CONTRACT_VERSION  # noqa: E402

OUTPUT_FIELDS = (
    "weather_date",
    "weather_year",
    "station_id",
    "station_name",
    "region_code",
    "region_name",
    "avg_temp",
    "min_temp",
    "max_temp",
    "rainfall_mm",
    "raw_avg_temp",
    "raw_min_temp",
    "raw_max_temp",
    "raw_rainfall_mm",
    "temperature_quality_flag",
    "rainfall_quality_flag",
    "observation_quality_flag",
    "station_mapping_version",
    "source_system",
    "source_collected_at",
    "source_file",
    "source_payload_hash",
    "data_contract_version",
    "asos_silver_version",
)


def parse_args():
    parser = argparse.ArgumentParser(
        description="ASOS Bronze를 관측소 일별 Silver로 변환"
    )
    parser.add_argument("--input", required=True, help="ASOS Bronze JSON 루트")
    parser.add_argument("--station-mapping", required=True, help="관측소-지역 매핑 CSV")
    parser.add_argument("--output", required=True, help="Silver Parquet 경로")
    parser.add_argument("--report", required=True, help="품질보고서 JSON 경로")
    parser.add_argument("--mode", choices=("overwrite", "append"), default="overwrite")
    return parser.parse_args()


def write_report(path: str, report: dict):
    report_path = Path(path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def normalized_text(column):
    return F.trim(F.coalesce(column.cast("string"), F.lit("")))


def parse_double(column):
    text = normalized_text(column)
    return F.when(
        text.isin("", "-", "null", "None"), F.lit(None).cast("double")
    ).otherwise(F.regexp_replace(text, ",", "").cast("double"))


def load_station_mapping(spark: SparkSession, path: str) -> DataFrame:
    return (
        spark.read.option("header", "true")
        .option("encoding", "UTF-8")
        .csv(path)
        .select(
            F.trim(F.col("station_id")).alias("mapping_station_id"),
            F.col("region_code").cast("int").alias("mapping_region_code"),
            F.trim(F.col("region_name")).alias("mapping_region_name"),
            F.trim(F.col("mapping_status")).alias("mapping_status"),
            F.trim(F.col("mapping_version")).alias("mapping_version"),
        )
    )


def build_asos_silver(bronze: DataFrame, station_mapping: DataFrame) -> DataFrame:
    exploded = bronze.select(
        F.col("metadata.collected_at").alias("source_collected_at"),
        F.input_file_name().alias("source_file"),
        F.explode(F.col("rows")).alias("row"),
    ).withColumn(
        "source_payload_hash",
        F.sha2(F.to_json(F.col("row"), options={"ignoreNullFields": "false"}), 256),
    )

    base = exploded.select(
        F.to_date(F.trim(F.col("row.tm")), "yyyy-MM-dd").alias("weather_date"),
        F.trim(F.col("row.stnId")).alias("station_id"),
        F.trim(F.col("row.stnNm")).alias("station_name"),
        normalized_text(F.col("row.avgTa")).alias("raw_avg_temp"),
        normalized_text(F.col("row.minTa")).alias("raw_min_temp"),
        normalized_text(F.col("row.maxTa")).alias("raw_max_temp"),
        normalized_text(F.col("row.sumRn")).alias("raw_rainfall_mm"),
        normalized_text(F.col("row.mi10MaxRn")).alias("raw_10m_max_rainfall"),
        normalized_text(F.col("row.hr1MaxRn")).alias("raw_1h_max_rainfall"),
        normalized_text(F.col("row.sumRnDur")).alias("raw_rainfall_duration"),
        normalized_text(F.col("row.iscs")).alias("raw_weather_phenomenon"),
        F.col("source_collected_at"),
        F.col("source_file"),
        F.col("source_payload_hash"),
    )

    parsed = (
        base.withColumn("parsed_avg_temp", parse_double(F.col("raw_avg_temp")))
        .withColumn("parsed_min_temp", parse_double(F.col("raw_min_temp")))
        .withColumn("parsed_max_temp", parse_double(F.col("raw_max_temp")))
        .withColumn("parsed_rainfall", parse_double(F.col("raw_rainfall_mm")))
        .withColumn(
            "parsed_rainfall_duration", parse_double(F.col("raw_rainfall_duration"))
        )
    )

    raw_numeric_columns = {
        "raw_avg_temp": "parsed_avg_temp",
        "raw_min_temp": "parsed_min_temp",
        "raw_max_temp": "parsed_max_temp",
        "raw_rainfall_mm": "parsed_rainfall",
    }
    invalid_numeric = F.lit(False)
    for raw_column, parsed_column in raw_numeric_columns.items():
        invalid_numeric = invalid_numeric | (
            (F.col(raw_column) != F.lit("")) & F.col(parsed_column).isNull()
        )

    all_temperatures_present = (
        F.col("parsed_min_temp").isNotNull()
        & F.col("parsed_avg_temp").isNotNull()
        & F.col("parsed_max_temp").isNotNull()
    )
    invalid_temperature_order = all_temperatures_present & ~(
        (F.col("parsed_min_temp") <= F.col("parsed_avg_temp"))
        & (F.col("parsed_avg_temp") <= F.col("parsed_max_temp"))
    )
    partial_temperature = ~all_temperatures_present

    precipitation_evidence = (
        F.col("raw_weather_phenomenon").rlike("비|소나기|눈|우박|진눈깨비|싸락눈")
        | (F.col("raw_10m_max_rainfall") != F.lit(""))
        | (F.col("raw_1h_max_rainfall") != F.lit(""))
        | (F.coalesce(F.col("parsed_rainfall_duration"), F.lit(0.0)) > F.lit(0.0))
    )
    blank_rainfall = F.col("raw_rainfall_mm") == F.lit("")

    joined = parsed.join(
        F.broadcast(station_mapping),
        parsed.station_id == station_mapping.mapping_station_id,
        "left",
    )
    mapped = (F.col("mapping_status") == F.lit("MAPPED")) & F.col(
        "mapping_region_code"
    ).isNotNull()

    return (
        joined.withColumn("weather_year", F.year(F.col("weather_date")))
        .withColumn("region_code", F.col("mapping_region_code"))
        .withColumn("region_name", F.col("mapping_region_name"))
        .withColumn(
            "avg_temp",
            F.when(invalid_temperature_order, F.lit(None).cast("double")).otherwise(
                F.col("parsed_avg_temp")
            ),
        )
        .withColumn(
            "min_temp",
            F.when(invalid_temperature_order, F.lit(None).cast("double")).otherwise(
                F.col("parsed_min_temp")
            ),
        )
        .withColumn(
            "max_temp",
            F.when(invalid_temperature_order, F.lit(None).cast("double")).otherwise(
                F.col("parsed_max_temp")
            ),
        )
        .withColumn(
            "rainfall_mm",
            F.when(blank_rainfall, F.lit(0.0)).otherwise(F.col("parsed_rainfall")),
        )
        .withColumn(
            "temperature_quality_flag",
            F.when(invalid_temperature_order, F.lit("INVALID_TEMPERATURE_ORDER"))
            .when(partial_temperature, F.lit("PARTIAL_TEMPERATURE"))
            .otherwise(F.lit("OK")),
        )
        .withColumn(
            "rainfall_quality_flag",
            F.when(
                (F.col("raw_rainfall_mm") != F.lit(""))
                & F.col("parsed_rainfall").isNull(),
                F.lit("INVALID_NUMERIC_VALUE"),
            )
            .when(blank_rainfall & precipitation_evidence, F.lit("BLANK_TRACE_AS_ZERO"))
            .when(blank_rainfall, F.lit("BLANK_DRY_AS_ZERO"))
            .otherwise(F.lit("OBSERVED_VALUE")),
        )
        .withColumn(
            "observation_quality_flag",
            F.when(~mapped, F.lit("UNMAPPED_STATION"))
            .when(invalid_numeric, F.lit("INVALID_NUMERIC_VALUE"))
            .when(invalid_temperature_order, F.lit("INVALID_TEMPERATURE_ORDER"))
            .when(partial_temperature, F.lit("PARTIAL_TEMPERATURE"))
            .otherwise(F.lit("OK")),
        )
        .withColumn("station_mapping_version", F.col("mapping_version"))
        .withColumn("source_system", F.lit("KMA_ASOS_DAILY"))
        .withColumn("data_contract_version", F.lit(CONTRACT_VERSION))
        .withColumn("asos_silver_version", F.lit(ASOS_SILVER_VERSION))
        .select(*OUTPUT_FIELDS)
    )


def count_duplicate_keys(dataframe: DataFrame) -> int:
    return (
        dataframe.groupBy("weather_date", "station_id")
        .count()
        .filter(F.col("count") > 1)
        .count()
    )


def main():
    args = parse_args()
    spark = (
        SparkSession.builder.appName("build-asos-silver")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")

    try:
        bronze = (
            spark.read.option("multiLine", "true")
            .option("recursiveFileLookup", "true")
            .json(args.input)
        )
        station_mapping = load_station_mapping(spark, args.station_mapping).cache()
        silver = build_asos_silver(bronze, station_mapping).cache()

        row_count = silver.count()
        duplicate_key_count = count_duplicate_keys(silver)
        invalid_date_count = silver.filter(F.col("weather_date").isNull()).count()
        unmapped_station_row_count = silver.filter(
            F.col("observation_quality_flag") == F.lit("UNMAPPED_STATION")
        ).count()
        invalid_numeric_row_count = silver.filter(
            F.col("observation_quality_flag") == F.lit("INVALID_NUMERIC_VALUE")
        ).count()
        invalid_temperature_order_count = silver.filter(
            F.col("temperature_quality_flag") == F.lit("INVALID_TEMPERATURE_ORDER")
        ).count()
        partial_temperature_count = silver.filter(
            F.col("temperature_quality_flag") == F.lit("PARTIAL_TEMPERATURE")
        ).count()
        station_count = silver.select("station_id").distinct().count()
        region_count = silver.select("region_code").distinct().count()
        min_date, max_date = silver.agg(
            F.min("weather_date"), F.max("weather_date")
        ).first()
        rainfall_status_counts = {
            row["rainfall_quality_flag"]: row["count"]
            for row in silver.groupBy("rainfall_quality_flag").count().collect()
        }
        fatal_errors = {
            "empty_input": row_count == 0,
            "duplicate_station_date_count": duplicate_key_count,
            "invalid_date_count": invalid_date_count,
            "unmapped_station_row_count": unmapped_station_row_count,
            "invalid_numeric_row_count": invalid_numeric_row_count,
        }
        report = {
            "status": "FAIL" if any(fatal_errors.values()) else "PASS",
            "row_count": row_count,
            "station_count": station_count,
            "region_count": region_count,
            "min_date": min_date.isoformat() if min_date else None,
            "max_date": max_date.isoformat() if max_date else None,
            "invalid_temperature_order_count": invalid_temperature_order_count,
            "partial_temperature_row_count": partial_temperature_count,
            "rainfall_quality_counts": rainfall_status_counts,
            "fatal_errors": fatal_errors,
            "data_contract_version": CONTRACT_VERSION,
            "asos_silver_version": ASOS_SILVER_VERSION,
        }
        write_report(args.report, report)
        if report["status"] == "FAIL":
            raise RuntimeError(f"ASOS Silver 품질검사 실패: {fatal_errors}")

        (silver.write.mode(args.mode).partitionBy("weather_year").parquet(args.output))

        print("ASOS Silver row count:", row_count)
        print("station count:", station_count)
        print("region count:", region_count)
        print("date range:", min_date, "~", max_date)
        print("rainfall quality:", rainfall_status_counts)
        print("invalid temperature order:", invalid_temperature_order_count)
        print("partial temperature rows:", partial_temperature_count)
        print("output:", args.output)
        print("validation report:", args.report)
        print("PASS: ASOS 관측소 일별 Silver를 생성했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
