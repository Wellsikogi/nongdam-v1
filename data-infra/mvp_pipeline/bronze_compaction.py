"""Losslessly gzip Bronze payload files while preserving relative paths."""

import gzip
import hashlib
import json
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

MANIFEST_NAME = "_compaction_manifest.json"
PAYLOAD_SUFFIXES = frozenset({".csv", ".json", ".jsonl", ".txt"})
CONTROL_NAMES = frozenset(
    {
        "_SUCCESS",
        "_pipeline_manifest.json",
        "_upload_manifest.json",
        "manifest.json",
    }
)
BUFFER_SIZE = 1024 * 1024


@dataclass(frozen=True)
class CompactionRecord:
    source_path: str
    output_path: str
    action: str
    source_size: int
    output_size: int
    source_sha256: str
    output_sha256: str


def sha256_file(path, *, opener=None):
    digest = hashlib.sha256()
    open_file = opener or Path(path).open
    with open_file("rb") as file:
        while chunk := file.read(BUFFER_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def is_control_file(path):
    path = Path(path)
    return path.name in CONTROL_NAMES or path.name.endswith(".metadata.json")


def should_compress(path):
    path = Path(path)
    return path.suffix.lower() in PAYLOAD_SUFFIXES and not is_control_file(path)


def output_relative_path(relative_source):
    relative_source = Path(relative_source)
    if should_compress(relative_source):
        return relative_source.with_name(relative_source.name + ".gz")
    return relative_source


def validate_roots(source_root, output_root):
    source_root = Path(source_root).resolve()
    output_root = Path(output_root).resolve()
    if not source_root.is_dir():
        raise RuntimeError(f"Source directory does not exist: {source_root}")
    if source_root == output_root:
        raise RuntimeError("Source and output directories must be different")
    try:
        output_root.relative_to(source_root)
    except ValueError:
        pass
    else:
        raise RuntimeError("Output directory must not be inside the source directory")
    return source_root, output_root


def _gzip_copy(source, destination, compresslevel):
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    with source.open("rb") as input_file, temporary.open("wb") as raw_output:
        with gzip.GzipFile(
            filename="",
            mode="wb",
            compresslevel=compresslevel,
            fileobj=raw_output,
            mtime=0,
        ) as compressed:
            shutil.copyfileobj(input_file, compressed, length=BUFFER_SIZE)
    os.replace(temporary, destination)


def _copy_one(source_root, output_root, source, compresslevel):
    relative_source = source.relative_to(source_root)
    relative_output = output_relative_path(relative_source)
    destination = output_root / relative_output
    source_hash = sha256_file(source)
    if should_compress(source):
        _gzip_copy(source, destination, compresslevel)
        restored_hash = sha256_file(
            destination,
            opener=lambda mode: gzip.open(destination, mode),
        )
        if restored_hash != source_hash:
            raise RuntimeError(f"Gzip round-trip hash mismatch: {source}")
        action = "gzip"
    else:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        if sha256_file(destination) != source_hash:
            raise RuntimeError(f"Copied file hash mismatch: {source}")
        action = "copy"

    return CompactionRecord(
        source_path=relative_source.as_posix(),
        output_path=relative_output.as_posix(),
        action=action,
        source_size=source.stat().st_size,
        output_size=destination.stat().st_size,
        source_sha256=source_hash,
        output_sha256=sha256_file(destination),
    )


def compact_tree(
    source_root,
    output_root,
    *,
    compresslevel=9,
    workers=4,
):
    source_root, output_root = validate_roots(source_root, output_root)
    if not 1 <= compresslevel <= 9:
        raise RuntimeError("compresslevel must be between 1 and 9")
    if workers <= 0:
        raise RuntimeError("workers must be positive")
    if output_root.exists() and any(output_root.iterdir()):
        raise RuntimeError(f"Output directory is not empty: {output_root}")
    output_root.mkdir(parents=True, exist_ok=True)

    source_files = sorted(path for path in source_root.rglob("*") if path.is_file())
    if not source_files:
        raise RuntimeError(f"Source directory has no files: {source_root}")
    if any(path.is_symlink() for path in source_files):
        raise RuntimeError("Symbolic links are not supported in Bronze compaction")

    outputs = [
        output_relative_path(path.relative_to(source_root)) for path in source_files
    ]
    if len(outputs) != len(set(outputs)):
        raise RuntimeError("Two source files resolve to the same compacted output path")

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(
                _copy_one,
                source_root,
                output_root,
                source,
                compresslevel,
            )
            for source in source_files
        ]
        records = [future.result() for future in futures]

    source_bytes = sum(record.source_size for record in records)
    output_bytes = sum(record.output_size for record in records)
    manifest = {
        "schema_version": "bronze_compaction_manifest_v1",
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source_root": str(source_root),
        "output_root": str(output_root),
        "codec": "gzip",
        "compresslevel": compresslevel,
        "payload_suffixes": sorted(PAYLOAD_SUFFIXES),
        "control_names": sorted(CONTROL_NAMES),
        "file_count": len(records),
        "gzip_file_count": sum(record.action == "gzip" for record in records),
        "copied_file_count": sum(record.action == "copy" for record in records),
        "source_bytes": source_bytes,
        "output_bytes": output_bytes,
        "size_ratio": output_bytes / source_bytes if source_bytes else 0,
        "records": [asdict(record) for record in records],
    }
    manifest_path = output_root / MANIFEST_NAME
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifest


def verify_compacted_tree(output_root, manifest_path=None):
    output_root = Path(output_root).resolve()
    manifest_path = Path(manifest_path or output_root / MANIFEST_NAME)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    errors = []
    verified_file_count = 0
    checked_source_bytes = 0
    checked_output_bytes = 0

    if manifest.get("schema_version") != "bronze_compaction_manifest_v1":
        errors.append("manifest_schema_version")

    records = manifest.get("records", [])
    expected_outputs = {record["output_path"] for record in records}
    actual_outputs = {
        path.relative_to(output_root).as_posix()
        for path in output_root.rglob("*")
        if path.is_file() and path.resolve() != manifest_path.resolve()
    }
    for unexpected in sorted(actual_outputs - expected_outputs):
        errors.append(f"unexpected:{unexpected}")

    for record in records:
        output = output_root / record["output_path"]
        if not output.is_file():
            errors.append(f"missing:{record['output_path']}")
            continue
        if output.stat().st_size != int(record["output_size"]):
            errors.append(f"output_size:{record['output_path']}")
            continue
        actual_output_hash = sha256_file(output)
        if actual_output_hash != record["output_sha256"]:
            errors.append(f"output_sha256:{record['output_path']}")
            continue
        if record["action"] == "gzip":
            restored_hash = sha256_file(
                output,
                opener=lambda mode, path=output: gzip.open(path, mode),
            )
        else:
            restored_hash = actual_output_hash
        if restored_hash != record["source_sha256"]:
            errors.append(f"source_sha256:{record['output_path']}")
            continue
        verified_file_count += 1
        checked_source_bytes += int(record["source_size"])
        checked_output_bytes += int(record["output_size"])

    expected_count = int(manifest.get("file_count", 0))
    if expected_count != len(records):
        errors.append("manifest_file_count")
    result = {
        "status": "PASS" if not errors else "FAIL",
        "expected_file_count": expected_count,
        "verified_file_count": verified_file_count,
        "source_bytes": checked_source_bytes,
        "output_bytes": checked_output_bytes,
        "errors": errors,
    }
    return result
