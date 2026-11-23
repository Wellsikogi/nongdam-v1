from pathlib import Path

import pytest

from mvp_pipeline.hdfs_storage import (
    iter_publishable_files,
    matches_manifest_destination,
    publish_path,
    validate_hdfs_destination,
    validate_source,
)


def test_manifest_destination_accepts_only_same_relocated_path():
    current = "/nongdam/prod/bronze/prices/year=2025/month=11/backfill"
    legacy = "/nongdam/dev/bronze/prices/year=2025/month=11/backfill"
    assert matches_manifest_destination(current, current)
    assert matches_manifest_destination(legacy, current)
    assert not matches_manifest_destination(
        "/nongdam/dev/bronze/prices/year=2025/month=10/backfill", current
    )
    assert not matches_manifest_destination(
        "/other/dev/bronze/prices/year=2025/month=11/backfill", current
    )
    assert not matches_manifest_destination(None, current)


class FakeClient:
    def __init__(self):
        self.directories = []
        self.files = []
        self.bytes = []
        self.contents = {}

    def mkdirs(self, path):
        self.directories.append(path)

    def create_file(self, local_path, hdfs_path, overwrite=True):
        self.files.append((Path(local_path).name, hdfs_path, overwrite))
        self.contents[hdfs_path] = Path(local_path).read_bytes()

    def create_bytes(self, hdfs_path, content, overwrite=True):
        self.bytes.append((hdfs_path, content, overwrite))

    def open_bytes(self, hdfs_path):
        return self.contents[hdfs_path]


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self.payload = payload or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self.payload


def test_destination_must_stay_below_configured_layer():
    assert (
        str(
            validate_hdfs_destination(
                "/nongdam/dev/bronze/auction/year=2026",
                "/nongdam/dev",
            )
        )
        == "/nongdam/dev/bronze/auction/year=2026"
    )

    with pytest.raises(RuntimeError, match="운영 루트"):
        validate_hdfs_destination("/other/bronze/auction", "/nongdam/dev")

    with pytest.raises(RuntimeError, match="첫 디렉터리"):
        validate_hdfs_destination("/nongdam/dev/handoff", "/nongdam/dev")


@pytest.mark.parametrize(
    "path",
    ["team_handoff/result.csv", "data/foo_smoke/result.json", "sample_data/raw.txt"],
)
def test_local_only_source_is_rejected(tmp_path, path):
    target = tmp_path / path
    target.parent.mkdir(parents=True)
    target.write_text("x", encoding="utf-8")
    with pytest.raises(RuntimeError, match="로컬 전용"):
        validate_source(target)


def test_system_temporary_parent_does_not_block_valid_source(tmp_path):
    target = tmp_path / "bronze" / "auction" / "part.json"
    target.parent.mkdir(parents=True)
    target.write_text("{}", encoding="utf-8")

    assert validate_source(target) == target


def test_publish_filters_files_and_writes_manifest(tmp_path):
    source = tmp_path / "auction"
    source.mkdir()
    (source / "part.json").write_text('{"ok": true}', encoding="utf-8")
    (source / "memo.md").write_text("local note", encoding="utf-8")
    (source / "_SUCCESS").write_bytes(b"")

    assert [path.name for path in iter_publishable_files(source)] == [
        "_SUCCESS",
        "part.json",
    ]

    client = FakeClient()
    manifest = publish_path(
        source,
        "/nongdam/dev/bronze/auction/year=2026",
        client=client,
        hdfs_root="/nongdam/dev",
    )

    assert manifest["file_count"] == 2
    assert {row[0] for row in client.files} == {"_SUCCESS", "part.json"}
    assert client.bytes[0][0].endswith("/_upload_manifest.json")


def test_publish_include_names_excludes_unapproved_local_reference(tmp_path):
    source = tmp_path / "reference"
    source.mkdir()
    (source / "approved.csv").write_text("ok", encoding="utf-8")
    (source / "local-generated.csv").write_text("local", encoding="utf-8")
    client = FakeClient()

    manifest = publish_path(
        source,
        "/nongdam/dev/reference/domain",
        client=client,
        hdfs_root="/nongdam/dev",
        include_names=("approved.csv",),
    )

    assert manifest["file_count"] == 1
    assert [row[0] for row in client.files] == ["approved.csv"]


def test_dry_run_does_not_call_hdfs(tmp_path):
    source = tmp_path / "prices.json"
    source.write_text("{}", encoding="utf-8")
    client = FakeClient()

    manifest = publish_path(
        source,
        "/nongdam/dev/bronze/prices/date=2026-09-07",
        client=client,
        hdfs_root="/nongdam/dev",
        dry_run=True,
    )

    assert manifest["file_count"] == 1
    assert not client.files
    assert not client.bytes


def test_verified_publish_reads_back_every_uploaded_file(tmp_path):
    source = tmp_path / "bronze" / "auction"
    source.mkdir(parents=True)
    (source / "part.json").write_text('{"rows": []}', encoding="utf-8")
    client = FakeClient()

    manifest = publish_path(
        source,
        "/nongdam/dev/bronze/auction/date=2026-09-04",
        client=client,
        hdfs_root="/nongdam/dev",
        verify_upload=True,
    )

    assert manifest["verification_enabled"] is True
    assert manifest["verified_file_count"] == 1


def test_webhdfs_exists_distinguishes_missing_and_present(monkeypatch):
    from mvp_pipeline.hdfs_storage import WebHdfsClient

    client = WebHdfsClient("http://namenode:9870")
    responses = iter(
        [
            FakeResponse(404),
            FakeResponse(200, {"FileStatus": {"type": "FILE"}}),
        ]
    )
    monkeypatch.setattr(client.session, "get", lambda *args, **kwargs: next(responses))

    assert client.exists("/nongdam/dev/missing") is False
    assert client.exists("/nongdam/dev/present") is True


def test_webhdfs_delete_is_idempotent(monkeypatch):
    from mvp_pipeline.hdfs_storage import WebHdfsClient

    client = WebHdfsClient("http://namenode:9870")
    responses = iter(
        [
            FakeResponse(404),
            FakeResponse(200, {"boolean": True}),
        ]
    )
    monkeypatch.setattr(
        client.session, "delete", lambda *args, **kwargs: next(responses)
    )

    assert client.delete("/nongdam/dev/missing", recursive=True) is False
    assert client.delete("/nongdam/dev/present", recursive=True) is True
