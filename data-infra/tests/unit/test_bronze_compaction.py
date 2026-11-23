import gzip
import json

import pytest

from mvp_pipeline.bronze_compaction import (
    MANIFEST_NAME,
    compact_tree,
    verify_compacted_tree,
)


def test_compacts_payloads_and_keeps_control_files(tmp_path):
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    (source / "nested").mkdir()
    payload = b'{"rows":[{"value":"same same same same"}]}'
    (source / "nested" / "payload.json").write_bytes(payload)
    manifest_content = b'{"status":"PASS"}'
    (source / "nested" / "manifest.json").write_bytes(manifest_content)
    (source / "part.parquet").write_bytes(b"PAR1-test")

    manifest = compact_tree(source, output, workers=2)

    assert manifest["file_count"] == 3
    assert manifest["gzip_file_count"] == 1
    assert gzip.open(output / "nested" / "payload.json.gz", "rb").read() == payload
    assert (output / "nested" / "manifest.json").read_bytes() == manifest_content
    assert (output / "part.parquet").read_bytes() == b"PAR1-test"
    assert (output / MANIFEST_NAME).is_file()
    assert verify_compacted_tree(output)["status"] == "PASS"


def test_verifier_detects_corrupted_output(tmp_path):
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    (source / "payload.txt").write_text("weather payload", encoding="utf-8")
    compact_tree(source, output)
    (output / "payload.txt.gz").write_bytes(b"broken")

    result = verify_compacted_tree(output)

    assert result["status"] == "FAIL"
    assert result["errors"] == ["output_size:payload.txt.gz"]


def test_rejects_output_inside_source(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "payload.json").write_text(json.dumps({"ok": True}), encoding="utf-8")

    with pytest.raises(RuntimeError, match="must not be inside"):
        compact_tree(source, source / "output")


def test_verifier_rejects_unexpected_output(tmp_path):
    source = tmp_path / "source"
    output = tmp_path / "output"
    source.mkdir()
    (source / "payload.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
    compact_tree(source, output)
    (output / "stale.json.gz").write_bytes(b"stale")

    result = verify_compacted_tree(output)

    assert result["status"] == "FAIL"
    assert "unexpected:stale.json.gz" in result["errors"]
