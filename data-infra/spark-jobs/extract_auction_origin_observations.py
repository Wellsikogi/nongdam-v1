"""경매 Silver에서 실제로 사용된 산지코드·산지명 조합을 추출한다."""

import argparse
import csv
from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql import functions as F


def parse_args():
    parser = argparse.ArgumentParser(
        description="경매 Silver 실제 산지코드 관측 CSV 생성"
    )
    parser.add_argument("--input", required=True, help="경매 Silver Parquet 경로")
    parser.add_argument(
        "--input-format",
        choices=("parquet", "bronze-json"),
        default="parquet",
        help="입력 형식",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="산지코드 관측 CSV 경로",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    spark = (
        SparkSession.builder.appName("extract-auction-origin-observations")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")

    try:
        if args.input_format == "bronze-json":
            source = (
                spark.read.option("multiLine", "true")
                .option("recursiveFileLookup", "true")
                .json(args.input)
                .select(F.explode("rows").alias("row"))
                .select(
                    F.trim(F.col("row.plor_cd")).alias("origin_code"),
                    F.trim(F.col("row.plor_nm")).alias("origin_name"),
                )
            )
        else:
            source = (
                spark.read.option("recursiveFileLookup", "true")
                .parquet(args.input)
                .select(
                    F.trim(F.col("origin_code")).alias("origin_code"),
                    F.trim(F.col("origin_name")).alias("origin_name"),
                )
            )

        trades = source.filter(
            F.col("origin_code").isNotNull() & (F.col("origin_code") != "")
        )

        observations = (
            trades.groupBy("origin_code", "origin_name")
            .agg(F.count("*").alias("row_count"))
            .orderBy("origin_code", F.desc("row_count"), "origin_name")
            .collect()
        )

        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(
                file,
                fieldnames=("origin_code", "origin_name", "row_count"),
            )
            writer.writeheader()
            for row in observations:
                writer.writerow(
                    {
                        "origin_code": row["origin_code"],
                        "origin_name": row["origin_name"] or "",
                        "row_count": row["row_count"],
                    }
                )

        distinct_code_count = len({row["origin_code"] for row in observations})
        print("경매 산지코드 관측 결과")
        print("observed code-name combinations:", len(observations))
        print("distinct origin codes:", distinct_code_count)
        print("output:", args.output.resolve())
        print("PASS: 실제 경매 산지코드 관측 CSV를 생성했습니다.")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
