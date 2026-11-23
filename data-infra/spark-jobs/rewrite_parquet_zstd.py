#!/usr/bin/env python3
"""Rewrite one Silver leaf partition as compact ZSTD Parquet and validate it."""

import argparse
import json
import math
from pathlib import Path


def parse_columns(value):
    return [column.strip() for column in (value or "").split(",") if column.strip()]


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Source Silver leaf path")
    parser.add_argument("--output", required=True, help="Temporary ZSTD output path")
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--target-file-mb", type=int, default=256)
    parser.add_argument("--zstd-level", type=int, default=6)
    parser.add_argument("--key-columns", default="")
    parser.add_argument("--sum-columns", default="")
    parser.add_argument("--mode", choices=("error", "overwrite"), default="error")
    return parser.parse_args()


def content_size(spark, path):
    hadoop_path = spark._jvm.org.apache.hadoop.fs.Path(path)
    filesystem = hadoop_path.getFileSystem(spark._jsc.hadoopConfiguration())
    return int(filesystem.getContentSummary(hadoop_path).getLength())


def duplicate_key_count(frame, key_columns):
    from pyspark.sql import functions as F

    if not key_columns:
        return None
    return frame.groupBy(*key_columns).count().filter(F.col("count") > 1).count()


def column_sums(frame, columns):
    from pyspark.sql import functions as F

    if not columns:
        return {}
    row = frame.agg(
        *[
            F.sum(F.col(column).cast("decimal(38,12)")).alias(column)
            for column in columns
        ]
    ).first()
    return {
        column: None if row[column] is None else str(row[column]) for column in columns
    }


def main():
    args = parse_args()
    if args.input.rstrip("/") == args.output.rstrip("/"):
        raise RuntimeError("Input and output paths must be different")
    if args.target_file_mb <= 0:
        raise RuntimeError("target-file-mb must be positive")
    if not 1 <= args.zstd_level <= 22:
        raise RuntimeError("zstd-level must be between 1 and 22")

    from pyspark.sql import SparkSession

    key_columns = parse_columns(args.key_columns)
    sum_columns = parse_columns(args.sum_columns)
    spark = (
        SparkSession.builder.appName("rewrite-parquet-zstd")
        .config("spark.sql.session.timeZone", "Asia/Seoul")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("WARN")
    spark.conf.set("spark.sql.parquet.compression.codec", "zstd")
    spark.sparkContext._jsc.hadoopConfiguration().setInt(
        "parquet.compression.codec.zstd.level",
        args.zstd_level,
    )

    try:
        source = spark.read.parquet(args.input).cache()
        source_count = source.count()
        if source_count == 0:
            raise RuntimeError("Source Silver partition has no rows")
        missing_columns = sorted(
            (set(key_columns) | set(sum_columns)) - set(source.columns)
        )
        if missing_columns:
            raise RuntimeError(f"Unknown validation columns: {missing_columns}")

        input_bytes = content_size(spark, args.input)
        target_bytes = args.target_file_mb * 1024 * 1024
        target_files = max(1, math.ceil(input_bytes / target_bytes))
        spark.conf.set("spark.sql.shuffle.partitions", target_files)

        (
            source.repartition(target_files)
            .write.mode(args.mode)
            .option("compression", "zstd")
            .parquet(args.output)
        )

        rewritten = spark.read.parquet(args.output).cache()
        output_count = rewritten.count()
        schema_matches = source.schema.json() == rewritten.schema.json()
        source_only_count = source.exceptAll(rewritten).limit(1).count()
        output_only_count = rewritten.exceptAll(source).limit(1).count()
        source_duplicates = duplicate_key_count(source, key_columns)
        output_duplicates = duplicate_key_count(rewritten, key_columns)
        source_sums = column_sums(source, sum_columns)
        output_sums = column_sums(rewritten, sum_columns)
        output_bytes = content_size(spark, args.output)

        errors = []
        if source_count != output_count:
            errors.append("row_count")
        if not schema_matches:
            errors.append("schema")
        if source_only_count or output_only_count:
            errors.append("row_content")
        if source_duplicates != output_duplicates:
            errors.append("duplicate_key_count")
        if source_sums != output_sums:
            errors.append("numeric_sums")

        report = {
            "status": "PASS" if not errors else "FAIL",
            "input": args.input,
            "output": args.output,
            "codec": "zstd",
            "zstd_level": args.zstd_level,
            "target_file_mb": args.target_file_mb,
            "target_file_count": target_files,
            "input_bytes": input_bytes,
            "output_bytes": output_bytes,
            "size_ratio": output_bytes / input_bytes if input_bytes else 0,
            "source_row_count": source_count,
            "output_row_count": output_count,
            "schema_matches": schema_matches,
            "source_only_sample_count": source_only_count,
            "output_only_sample_count": output_only_count,
            "key_columns": key_columns,
            "source_duplicate_key_count": source_duplicates,
            "output_duplicate_key_count": output_duplicates,
            "sum_columns": sum_columns,
            "source_sums": source_sums,
            "output_sums": output_sums,
            "errors": errors,
        }
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if errors:
            raise RuntimeError(f"ZSTD rewrite validation failed: {errors}")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
