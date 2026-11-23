#!/usr/bin/env python3
"""Losslessly gzip one locally staged HDFS Bronze partition."""

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Extracted Bronze partition")
    parser.add_argument("--output", required=True, help="Compacted output directory")
    parser.add_argument("--compresslevel", type=int, default=9, choices=range(1, 10))
    parser.add_argument("--workers", type=int, default=4)
    return parser.parse_args()


def main():
    from mvp_pipeline.bronze_compaction import compact_tree

    args = parse_args()
    manifest = compact_tree(
        args.input,
        args.output,
        compresslevel=args.compresslevel,
        workers=args.workers,
    )
    print(
        json.dumps(
            {
                "status": "PASS",
                "file_count": manifest["file_count"],
                "source_bytes": manifest["source_bytes"],
                "output_bytes": manifest["output_bytes"],
                "size_ratio": manifest["size_ratio"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
