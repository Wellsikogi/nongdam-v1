#!/usr/bin/env python3
"""
뚝딱이형 채널 영상을 블로그 글과 짝지어 recipes.csv 에 youtube_url 을 채운다.

  set YOUTUBE_API_KEY=...
  python match_youtube.py                   # 전체
  python match_youtube.py --no-comments     # 댓글 없이 제목만으로 (쿼터 100 유닛)
  python match_youtube.py --comment-limit 300

왜 제목만으로는 안 되는가
-------------------------
2024년 이후 영상 제목이 '싸면 쌀수록 맛집인 음식', '의사들이 절대 안 먹는 음식
1위' 처럼 후킹형으로 바뀌었다. 요리 이름이 제목에 아예 없어서 블로그 제목과
비교할 게 없다.

대신 채널 주인이 영상마다 고정 댓글을 단다. 그 안에 이런 문장이 있다.

  "뚝딱이형 레시피는 www.뚝딱이형.com 블로그에서 글로 보실 수 있습니다.
   블로그에 '쫄면'을 검색하시면 더욱 쉽게 찾으실 수 있습니다."

따옴표 안이 곧 요리 이름이다. 이걸 뽑아 쓰면 제목이 아무리 후킹형이어도
어떤 요리인지 알 수 있다. 이 스크립트의 1순위 신호가 이것이다.

짝짓는 순서
-----------
  1. 고정 댓글의 블로그 글 링크 (chef-choice.tistory.com/731) — 있으면 확정
  2. 고정 댓글의 검색 키워드 ('쫄면') 가 블로그 제목에 들어있는 글
  3. 제목 유사도

2, 3번은 후보가 여럿일 수 있어서 글 작성일과 영상 업로드일의 근접도로 고른다.
블로그 글은 보통 영상과 비슷한 시기에 올라온다.

쿼터
----
  channels 1 + playlistItems (영상 50개당 1) + videos (50개당 1)
  + commentThreads (영상 1개당 1). 영상 2,436개면 약 2,534 유닛으로
  하루 한도 10,000 안에 들어간다. search.list(1회 100유닛)는 쓰지 않는다.
응답은 cache/ 에 저장되어 다시 돌릴 때 재사용된다.
"""
import argparse
import collections
import csv
import json
import os
import re
import sys
import time
import unicodedata
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path

import requests

# 윈도우 기본 콘솔은 cp949 라서 한글 로그가 깨지거나 UnicodeEncodeError 로 죽는다.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).parent
CACHE = ROOT / "cache"
OUT = ROOT / "out"
API = "https://www.googleapis.com/youtube/v3"
CHANNEL_ID = "UC0htUSwcxfSGNfK_5Q28JkA"      # 1분요리 뚝딱이형 (@1mincook)

QUOTES = "'\"‘’“”「」"
RE_BLOG_LINK = re.compile(r"chef-choice\.tistory\.com/(\d{1,4})")
RE_SEARCH_HINT = re.compile(
    r"블로그에\s*[%s]\s*([^%s]{1,30}?)\s*[%s]\s*(?:을|를|이|가)?\s*검색" % (QUOTES, QUOTES, QUOTES)
)
RE_DURATION = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")


class Skip(Exception):
    """이 영상만 건너뛰면 되는 경우(댓글 차단 등). 실행 전체를 멈추지 않는다."""


# 영상 하나의 문제일 뿐이라 건너뛰어야 하는 사유들. 이걸 SystemExit 로 처리하면
# 2,000개 훑다가 댓글 꺼둔 영상 하나에서 실행 전체가 죽는다.
SKIPPABLE = {"commentsDisabled", "videoNotFound", "forbidden", "processingFailure"}


class Quota:
    """이번 실행에서 쓴 쿼터를 센다. 캐시에서 읽은 건 세지 않는다."""

    def __init__(self):
        self.used = 0

    def spend(self, units):
        self.used += units


def api_get(session, endpoint, params, key, quota, cost):
    params = dict(params, key=key)
    for attempt in range(3):
        res = session.get(f"{API}/{endpoint}", params=params, timeout=25)
        if res.status_code == 200:
            quota.spend(cost)
            return res.json()
        if res.status_code in (403, 404):
            body = res.json().get("error", {})
            reason = (body.get("errors") or [{}])[0].get("reason", "")
            if reason in ("quotaExceeded", "dailyLimitExceeded"):
                raise SystemExit(
                    "\n쿼터 소진. 내일 다시 돌리면 cache/ 덕분에 받은 데까지는 건너뛴다.\n"
                    f"이번 실행에서 쓴 양: 약 {quota.used} 유닛"
                )
            if reason in SKIPPABLE:
                quota.spend(cost)      # 실패해도 쿼터는 나간다
                raise Skip(reason)
            raise SystemExit(f"{res.status_code} {reason}: {body.get('message', '')}")
        if res.status_code in (429, 500, 503):
            time.sleep(2 * (attempt + 1))
            continue
        raise SystemExit(f"HTTP {res.status_code}: {res.text[:300]}")
    raise SystemExit(f"{endpoint} 재시도 실패")


def iso8601_seconds(text):
    m = RE_DURATION.match(text or "")
    if not m:
        return 0
    h, mi, s = (int(g or 0) for g in m.groups())
    return h * 3600 + mi * 60 + s


def load_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def collect_videos(session, key, quota):
    """채널의 모든 영상(제목/길이/임베드 가능 여부/업로드일)."""
    path = CACHE / "youtube_videos.json"
    cached = load_json(path, None)
    if cached:
        print(f"영상 목록 캐시 사용 — {len(cached)}개 (쿼터 0)")
        return cached

    ch = api_get(session, "channels", {"part": "contentDetails", "id": CHANNEL_ID}, key, quota, 1)
    items = ch.get("items") or []
    if items:
        uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    else:
        # 업로드 재생목록 ID 는 채널 ID 의 UC 를 UU 로 바꾼 값이다.
        uploads = "UU" + CHANNEL_ID[2:]
        print(f"채널 조회가 비었다. 업로드 재생목록을 {uploads} 로 가정한다.")

    video_ids, token = [], None
    while True:
        page = api_get(session, "playlistItems", {
            "part": "contentDetails", "playlistId": uploads,
            "maxResults": 50, "pageToken": token or "",
        }, key, quota, 1)
        video_ids += [i["contentDetails"]["videoId"] for i in page.get("items", [])]
        token = page.get("nextPageToken")
        if not token:
            break
    print(f"  영상 ID {len(video_ids)}개")

    videos = []
    for i in range(0, len(video_ids), 50):
        page = api_get(session, "videos", {
            "part": "snippet,contentDetails,status",
            "id": ",".join(video_ids[i:i + 50]), "maxResults": 50,
        }, key, quota, 1)
        for it in page.get("items", []):
            videos.append({
                "video_id": it["id"],
                "title": unicodedata.normalize("NFC", it["snippet"]["title"]).strip(),
                "published_at": it["snippet"]["publishedAt"][:10],
                "duration_sec": iso8601_seconds(it["contentDetails"]["duration"]),
                "embeddable": bool(it["status"].get("embeddable")),
            })

    print(f"영상 {len(videos)}개 수집 — 쿼터 약 {quota.used} 유닛")
    save_json(path, videos)
    return videos


def collect_hints(session, key, quota, videos, limit=None):
    """
    영상별 채널 주인 댓글에서 블로그 글 링크와 검색 키워드를 뽑는다.
    반환: {video_id: {"post_id": int, "keyword": str}}
    """
    path = CACHE / "youtube_hints.json"
    hints = load_json(path, {})
    todo = [v for v in videos if v["video_id"] not in hints]
    if limit:
        todo = todo[:limit]
    if not todo:
        print(f"고정 댓글 캐시 사용 — {len(hints)}개 (쿼터 0)")
        return hints

    print(f"고정 댓글 읽는 중 — 남은 영상 {len(todo)}개 (약 {len(todo)} 유닛)")
    for n, v in enumerate(todo, 1):
        try:
            page = api_get(session, "commentThreads", {
                "part": "snippet", "videoId": v["video_id"], "maxResults": 100,
                "order": "relevance", "textFormat": "plainText",
            }, key, quota, 1)
        except Skip:
            hints[v["video_id"]] = {"post_id": 0, "keyword": ""}
            continue
        except SystemExit:
            save_json(path, hints)
            raise

        post_id, keyword = 0, ""
        for th in page.get("items", []):
            body = th["snippet"]["topLevelComment"]["snippet"]
            text = body.get("textOriginal", "")
            is_owner = body.get("authorChannelId", {}).get("value") == CHANNEL_ID
            if not is_owner:
                continue        # 시청자가 남긴 링크는 다른 글일 수 있으니 안 믿는다
            m = RE_BLOG_LINK.search(text)
            if m:
                post_id = int(m.group(1))
            m = RE_SEARCH_HINT.search(text)
            if m and not keyword:
                keyword = unicodedata.normalize("NFC", m.group(1)).strip()
            if post_id and keyword:
                break
        hints[v["video_id"]] = {"post_id": post_id, "keyword": keyword}

        if n % 100 == 0:
            kw = sum(1 for h in hints.values() if h["keyword"])
            print(f"  {n}/{len(todo)} — 키워드 {kw}개, 쿼터 {quota.used}", flush=True)
            save_json(path, hints)

    save_json(path, hints)
    kw = sum(1 for h in hints.values() if h["keyword"])
    lk = sum(1 for h in hints.values() if h["post_id"])
    print(f"고정 댓글 끝 — 검색 키워드 {kw}개 / 직접 링크 {lk}개")
    return hints


# --- 제목 유사도 -----------------------------------------------------------

# 괄호 안은 지우지 않는다. 이 블로그는 '반찬이 필요없는 솥밥 만드는 방법
# (스테이크 솥밥 레시피)' 처럼 괄호 안에 진짜 요리 이름을 넣는 일이 잦아서,
# 괄호를 지우면 매칭의 핵심 단서가 통째로 날아간다.
RE_NOISE = re.compile(
    r"(레시피|만드는\s*법|만드는\s*방법|끓이는\s*방법|만들기|황금레시피|"
    r"shorts|Shorts|#\S+|\[[^\]]*\]|\(\s*(?:feat|Feat|FEAT)[^)]*\))"
)


def normalize(text):
    """비교용으로 제목을 납작하게 만든다 — 공백/기호/흔한 꼬리말 제거."""
    t = RE_NOISE.sub(" ", unicodedata.normalize("NFC", text or ""))
    return re.sub(r"[^0-9A-Za-z가-힣]", "", t).lower()


def bigrams(text):
    return {text[i:i + 2] for i in range(len(text) - 1)} or {text}


def kw_coverage(gkw, ga):
    """
    키워드의 2-gram 중 블로그 제목에 들어있는 비율.

    단순 부분일치로는 어순이 다르면 놓친다 — 키워드 '기사식당제육볶음' 과
    제목 '제육볶음 레시피, 기사식당 스타일로' 는 같은 요리인데 substring
    검사로는 안 걸린다. 2-gram 포함률로 보면 6/7 로 잡힌다.
    """
    return len(gkw & ga) / len(gkw) if gkw else 0.0


def title_score(a, ga, b, gb):
    """0~1. 2-gram 자카드로 먼저 거르고, 살아남은 쌍만 비싼 비교를 한다."""
    if not a or not b:
        return 0.0
    jac = len(ga & gb) / len(ga | gb)
    if jac < 0.12:
        return jac
    return 0.5 * SequenceMatcher(None, a, b).ratio() + 0.5 * jac


def as_date(text):
    """'2021-07-24' 와 '2021-07-24T08:00:05Z' 를 모두 받는다."""
    try:
        return date(*map(int, (text or "")[:10].split("-")))
    except (ValueError, TypeError):
        return None


def days_apart(d1, d2):
    a, b = as_date(d1), as_date(d2)
    return None if a is None or b is None else abs((a - b).days)


def date_bonus(delta):
    """
    같은 시기에 올라온 글/영상에 가산점. 블로그 글은 보통 영상 전후 며칠 안에
    올라온다. 몇 년씩 떨어져 있으면 감점해서 엉뚱한 짝을 막는다.
    """
    if delta is None:
        return 0.0
    if delta <= 7:
        return 0.20
    if delta <= 30:
        return 0.10
    if delta <= 120:
        return 0.03
    if delta > 540:
        return -0.25
    return 0.0


def confidence_of(method, delta):
    """
    검수 우선순위. '링크'는 댓글에 글 주소가 그대로 박혀 있어 날짜가 멀어도
    확실하다(개정판 글이 원본 영상을 가리키는 경우). 나머지는 추론이라
    날짜가 벌어질수록 의심한다.
    """
    if method == "링크":
        return "높음"
    if method == "키워드":
        return "높음" if (delta is not None and delta <= 30) else "중간"
    if method == "제목":
        return "중간"
    return "낮음"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api-key", default=os.environ.get("YOUTUBE_API_KEY", ""))
    ap.add_argument("--no-comments", action="store_true")
    ap.add_argument("--comment-limit", type=int, default=0)
    ap.add_argument("--min-score", type=float, default=0.55, help="제목 매칭 채택 하한")
    ap.add_argument("--min-keyword-score", type=float, default=0.25,
                    help="키워드 매칭 채택 하한. 이보다 낮으면 붙이지 않고 실패로 둔다")
    args = ap.parse_args()

    if not args.api_key:
        print("YOUTUBE_API_KEY 가 없다. 환경변수로 넣거나 --api-key 로 줘라.", file=sys.stderr)
        return 1
    recipes_path = OUT / "recipes.csv"
    if not recipes_path.exists():
        print("out/recipes.csv 가 없다. 먼저 parse_recipes.py 를 돌려라.", file=sys.stderr)
        return 1

    CACHE.mkdir(exist_ok=True)
    session = requests.Session()
    quota = Quota()

    videos = collect_videos(session, args.api_key, quota)
    hints = {} if args.no_comments else collect_hints(
        session, args.api_key, quota, videos, args.comment_limit or None)

    with recipes_path.open(encoding="utf-8-sig", newline="") as f:
        recipes = list(csv.DictReader(f))

    # 영상별 비교용 값을 한 번만 만들어 둔다 (글 782 x 영상 2,436 = 190만 번 비교).
    prepared = []
    for v in videos:
        b = normalize(v["title"])
        h = hints.get(v["video_id"]) or {}
        raw_kw = h.get("keyword", "")
        # '쭈꾸미삼겹살/상추겉절이' 처럼 두 요리를 묶어 적은 키워드가 있다.
        # 통째로 비교하면 어느 쪽과도 안 맞으므로 쪼개서 각각 본다.
        parts = [normalize(p) for p in re.split(r"[/,+·]", raw_kw)]
        kws = [(p, bigrams(p)) for p in parts if len(p) >= 2]
        prepared.append({
            "v": v, "b": b, "gb": bigrams(b),
            "post_id": h.get("post_id", 0),
            "kws": kws,
        })
    by_post = {p["post_id"]: p["v"] for p in prepared if p["post_id"]}

    stats = {"링크": 0, "키워드": 0, "제목": 0, "날짜근접": 0, "실패": 0}
    deltas = []

    for r in recipes:
        post_id = int(r["post_id"])
        a = normalize(r["title"])
        ga = bigrams(a)
        blog_date = r.get("published_at", "")
        hit = method = None
        score = 0.0

        if post_id in by_post:
            hit, method, score = by_post[post_id], "링크", 1.0
        else:
            # 검색 키워드가 블로그 제목을 가리키는 영상을 먼저 본다.
            pool = []
            for p in prepared:
                cov = max((kw_coverage(g, ga) for _, g in p["kws"]), default=0.0)
                exact = any(k in a for k, _ in p["kws"])
                if exact or cov >= 0.7:
                    best_kw = max(p["kws"], key=lambda kg: (kg[0] in a, len(kg[0])))[0]
                    pool.append((p, 1.0 if exact else cov, best_kw))
            method = "키워드" if pool else "제목"
            if not pool:
                pool = [(p, 0.0, "") for p in prepared]

            best, best_score = None, -1.0
            for p, cov, kw in pool:
                s = title_score(a, ga, p["b"], p["gb"])
                db = date_bonus(days_apart(blog_date, p["v"]["published_at"]))
                # 긴 키워드가 정확히 맞으면 날짜가 멀어도 깎지 않는다. 블로그가
                # 몇 해 전 영상을 뒤늦게 글로 정리하는 일이 잦아서, 여기서
                # 감점하면 정답이 엉뚱한 후보에게 밀린다.
                if db < 0 and cov >= 1.0 and len(kw) >= 4:
                    db = 0.0
                # 키워드가 길고 정확히 맞을수록 믿을 만하다. '겉절이'(3자) 같은
                # 흔한 말보다 '스테이크솥밥'(6자) 이 이겨야 한다.
                s += db + 0.25 * cov * min(len(kw) / 5.0, 1.0)
                if s > best_score:
                    best, best_score = p, s
            # 키워드로 좁힌 후보는 제목 하한 대신 낮은 하한을 건다. 블로그 글
            # 전부에 영상이 있는 게 아니라서(영상 2,436 vs 글 782), 억지로
            # 붙이느니 실패로 두는 편이 낫다 — 틀린 URL 이 화면에 뜨는 것보다는
            # 빈칸이 낫다.
            floor = args.min_keyword_score if method == "키워드" else args.min_score
            if best and best_score >= floor:
                hit, score = best["v"], min(1.0, max(0.0, best_score))
            elif method == "키워드":
                # 키워드 후보가 있었는데 점수가 미달이면 거기서 끝낸다. 날짜만
                # 보고 다시 고르면 키워드가 가리키지도 않는 영상이 붙는다.
                method = None
            else:
                # 마지막 시도: 글 작성일 ±14일 안에 올라온 영상만 놓고 다시 고른다.
                # 확정된 짝의 96%가 30일 이내라, 날짜는 그 자체로 강한 단서다.
                # 대신 근거가 약하므로 confidence 를 '낮음'으로 내려 검수하게 한다.
                near = [p for p in prepared
                        if (days_apart(blog_date, p["v"]["published_at"]) or 999) <= 14]
                best, best_score = None, -1.0
                for p in near:
                    s = title_score(a, ga, p["b"], p["gb"])
                    if s > best_score:
                        best, best_score = p, s
                if best and best_score >= 0.30:
                    hit, method, score = best["v"], "날짜근접", best_score
                else:
                    method = None

        if hit:
            delta = days_apart(blog_date, hit["published_at"])
            if delta is not None:
                deltas.append(delta)
            r.update({
                "youtube_url": f"https://www.youtube.com/watch?v={hit['video_id']}",
                "youtube_title": hit["title"],
                "match_score": f"{score:.3f}",
                "match_method": method,
                "video_id": hit["video_id"],
                "video_published": hit["published_at"][:10],
                "date_gap_days": "" if delta is None else delta,
                "duration_sec": hit["duration_sec"],
                "embeddable": "Y" if hit["embeddable"] else "N",
                "confidence": confidence_of(method, delta),
            })
            stats[method] += 1
        else:
            r.update({k: "" for k in ("youtube_url", "youtube_title", "match_score",
                                      "match_method", "video_id", "video_published",
                                      "date_gap_days", "duration_sec", "embeddable",
                                      "confidence")})
            stats["실패"] += 1

    fields = ["post_id", "url", "title", "published_at", "dish", "servings_note",
              "ingredient_count", "youtube_url", "youtube_title", "match_score",
              "match_method", "confidence", "video_id", "video_published",
              "date_gap_days", "duration_sec", "embeddable"]
    with recipes_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(recipes)

    with (OUT / "youtube_videos.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["video_id", "title", "published_at",
                                          "duration_sec", "embeddable"])
        w.writeheader()
        w.writerows(videos)

    unmatched = [r for r in recipes if not r["youtube_url"]]
    with (OUT / "unmatched.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["post_id", "url", "title", "published_at", "dish"],
                           extrasaction="ignore")
        w.writeheader()
        w.writerows(unmatched)

    total = len(recipes)
    matched = total - stats["실패"]
    print(f"\n글 {total}개 중 {matched}개 매칭 ({matched * 100 // max(1, total)}%)")
    print(f"  직접링크 {stats['링크']} / 검색키워드 {stats['키워드']} / "
          f"제목유사 {stats['제목']} / 날짜근접 {stats['날짜근접']} / 실패 {stats['실패']}")
    conf = collections.Counter(r["confidence"] for r in recipes if r["confidence"])
    print(f"  신뢰도 — 높음 {conf['높음']} / 중간 {conf['중간']} / 낮음 {conf['낮음']}"
          f"  (중간·낮음 {conf['중간'] + conf['낮음']}건만 검수하면 된다)")
    if deltas:
        deltas.sort()
        mid = deltas[len(deltas) // 2]
        near = sum(1 for d in deltas if d <= 30)
        print(f"  글-영상 날짜차 중앙값 {mid}일 / 30일 이내 {near}개 ({near * 100 // len(deltas)}%)")
    bad = sum(1 for r in recipes if r["embeddable"] == "N")
    if bad:
        print(f"  주의: 임베드 불가 {bad}개 — PIP 플레이어에서 안 나온다")
    print(f"  이번 실행 쿼터 약 {quota.used} 유닛")
    return 0


if __name__ == "__main__":
    sys.exit(main())
