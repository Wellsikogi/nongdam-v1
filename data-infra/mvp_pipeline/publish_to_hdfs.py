"""로컬 파이프라인 산출물을 허용된 HDFS 영역으로 발행하는 CLI."""

import argparse

from mvp_pipeline.common import configure_utf8_stdio
from mvp_pipeline.hdfs_storage import (
    WebHdfsClient,
    hdfs_settings_from_env,
    publish_path,
)


def parse_args():
    settings = hdfs_settings_from_env()
    parser = argparse.ArgumentParser(description="검증된 산출물을 HDFS에 적재")
    parser.add_argument("--source", required=True, help="로컬 파일 또는 디렉터리")
    parser.add_argument(
        "--destination",
        required=True,
        help=f"HDFS 목적지({settings['hdfs_root']} 아래)",
    )
    parser.add_argument("--hdfs-web-url", default=settings["base_url"])
    parser.add_argument("--hdfs-root", default=settings["hdfs_root"])
    parser.add_argument("--hdfs-user", default=settings["user"])
    parser.add_argument("--no-overwrite", action="store_true")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="업로드 직후 HDFS 파일을 재조회해 SHA-256을 비교",
    )
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main():
    configure_utf8_stdio()
    args = parse_args()
    client = WebHdfsClient(args.hdfs_web_url, user=args.hdfs_user)
    manifest = publish_path(
        args.source,
        args.destination,
        client=client,
        hdfs_root=args.hdfs_root,
        overwrite=not args.no_overwrite,
        dry_run=args.dry_run,
        verify_upload=args.verify,
    )
    print("HDFS destination:", manifest["destination"])
    print("uploaded file count:", manifest["file_count"])
    print("uploaded bytes:", manifest["total_bytes"])
    print("verified file count:", manifest["verified_file_count"])
    print("DRY RUN" if args.dry_run else "PASS: HDFS 적재를 완료했습니다.")


if __name__ == "__main__":
    main()
