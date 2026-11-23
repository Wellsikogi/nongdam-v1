#!/usr/bin/env python3
"""
chef-choice.tistory.com 글을 내려받아 캐시에 쌓는다.

파싱과 분리해 둔 이유 — 파서는 여러 번 고쳐 돌리게 되는데 그때마다 800번
요청을 다시 보내면 블로그에 민폐고 느리다. 원본 HTML 을 gzip 으로 눌러
cache/ 에 두고, 파서는 캐시만 읽는다.

  python fetch_posts.py                # 2 ~ 793 전체
  python fetch_posts.py --start 2 --end 50
  python fetch_posts.py --force        # 캐시 무시하고 다시 받기

robots.txt 는 /guestbook /manage /owner /admin /search 만 막고 글 페이지는
허용한다(2026-09 확인). bingbot 한정 Crawl-delay 20 이 걸려 있어 우리에게
강제되진 않지만, 개인 블로그인 만큼 기본 1.2초를 띄운다.
"""
import argparse
import gzip
import random
import sys
import time
from pathlib import Path

import requests

# 윈도우 기본 콘솔은 cp949 라서 한글 로그가 깨지거나 UnicodeEncodeError 로 죽는다.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = "https://chef-choice.tistory.com"
CACHE = Path(__file__).parent / "cache"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/192.0.2.1 Safari/537.36"


def cache_path(post_id: int) -> Path:
    return CACHE / f"{post_id}.html.gz"


def fetch_one(session: requests.Session, post_id: int, delay: float) -> str:
    """한 글을 받아 캐시에 저장한다. 반환값은 상태 문자열(로그용)."""
    url = f"{BASE}/{post_id}"
    for attempt in range(3):
        try:
            res = session.get(url, timeout=20, allow_redirects=True)
        except requests.RequestException as exc:
            if attempt == 2:
                return f"ERROR {type(exc).__name__}"
            time.sleep(delay * (attempt + 2))
            continue

        if res.status_code == 200:
            cache_path(post_id).write_bytes(gzip.compress(res.content))
            return "OK"
        if res.status_code == 404:
            return "404"
        # 429/503 은 우리가 너무 빨리 긁고 있다는 신호다. 쉬었다 다시 시도한다.
        if res.status_code in (429, 500, 502, 503, 504):
            if attempt == 2:
                return f"HTTP {res.status_code}"
            time.sleep(delay * 5 * (attempt + 1))
            continue
        return f"HTTP {res.status_code}"
    return "ERROR retries"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, default=2)
    ap.add_argument("--end", type=int, default=793)
    ap.add_argument("--delay", type=float, default=1.2, help="요청 간 대기(초)")
    ap.add_argument("--force", action="store_true", help="캐시가 있어도 다시 받는다")
    args = ap.parse_args()

    CACHE.mkdir(exist_ok=True)
    session = requests.Session()
    session.headers.update({"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"})

    ids = range(args.start, args.end + 1)
    stats = {"OK": 0, "CACHED": 0, "404": 0, "FAIL": 0}
    failed = []

    for i, post_id in enumerate(ids, 1):
        if cache_path(post_id).exists() and not args.force:
            stats["CACHED"] += 1
            continue

        status = fetch_one(session, post_id, args.delay)
        if status == "OK":
            stats["OK"] += 1
        elif status == "404":
            stats["404"] += 1
        else:
            stats["FAIL"] += 1
            failed.append((post_id, status))

        if i % 25 == 0 or status != "OK":
            done = stats["OK"] + stats["CACHED"] + stats["404"] + stats["FAIL"]
            print(f"[{done}/{len(ids)}] {post_id} {status}", flush=True)

        # 고정 간격으로 때리면 봇 티가 난다. 약간 흔들어 준다.
        time.sleep(args.delay + random.uniform(0, 0.4))

    print(f"\n완료 — 받음 {stats['OK']} / 캐시 {stats['CACHED']} / 없음 {stats['404']} / 실패 {stats['FAIL']}")
    if failed:
        print("실패 목록 (다시 실행하면 이어서 받는다):")
        for post_id, status in failed[:40]:
            print(f"  {post_id}: {status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
