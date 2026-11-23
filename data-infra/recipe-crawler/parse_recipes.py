#!/usr/bin/env python3
"""
캐시된 글에서 제목과 재료 목록을 뽑아 CSV 세 개로 만든다.

  python parse_recipes.py

  out/recipes.csv      글 1개 = 1행 (recipes 테이블 대응)
  out/ingredients.csv  재료 1개 = 1행 (recipe_ingredients 테이블 대응)
  out/parse_report.csv 재료를 못 찾은 글 — 손으로 확인할 대상

본문 형식이 한 가지가 아니다. 확인된 것만 세 가지다.
  (1) [재료] ... [재료 준비] ... [조리 순서]   초기 글
  (2) 재료 ... 1. 2. 3.                        대부분
  (3) [돼지사골육수] [순댓국] ...              부위별로 재료가 쪼개진 글
그래서 '재료' 머리글을 찾고 '조리 단계처럼 보이는 줄'에서 끊는 방식으로 간다.
"""
import csv
import gzip
import re
import sys
import unicodedata
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

# 윈도우 기본 콘솔은 cp949 라서 한글 로그가 깨지거나 UnicodeEncodeError 로 죽는다.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).parent
CACHE = ROOT / "cache"
OUT = ROOT / "out"

# 줄바꿈으로 취급할 블록 태그. span/b/strong 같은 인라인 태그에서 줄을 끊으면
# "김밥용 김 : 5 장" 이 네 줄로 쪼개진다 - 실제로 이 블로그가 그렇게 생겼다.
BLOCK_TAGS = {
    "p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
    "table", "tr", "td", "th", "blockquote", "figure", "figcaption",
    "section", "article", "hr", "pre", "center", "dl", "dt", "dd",
}
DROP_TAGS = {"script", "style", "noscript"}

# 본문이 아니라 스킨/광고/플러그인이 남긴 줄
JUNK = (
    "adsbygoogle", "window.", "if(window", "observeAdsenseUnfilledState",
    "ReactionButton", "ReactionApiUrl", "ReactionReqBody", "entryId",
    "728x90", "반응형", "공유하기", "게시글 관리", "구독하기", "저작자표시",
    "동영상 서비스가 종료", "티스토리툴바", "카테고리 글", "관련글",
)

# 재료 머리글. 앞에 수식어가 붙는 글이 많다 — "매운 양념 막창 재료",
# "데리야끼 막창 재료" 처럼 한 글에 재료 블록이 둘 이상인 경우도 있다.
# 줄이 '재료'로 끝나야 하므로 "재료 준비"(조리 단계 머리글)는 걸리지 않는다.
# 기준 메모가 머리글과 한 줄인 글도 있다 — "재료 (2박스 기준)".
RE_ING_HEADER = re.compile(
    r"^[\[\<\(【]?\s*(?:(?P<prefix>[^:：\]\>】]{0,20}?)\s)?재\s*료\s*"
    r"(?:목록|준비물)?\s*(?:\((?P<note>[^)]*)\))?\s*[\]\>\)】]?\s*[:：]?\s*$"
)
RE_SECTION_HEADER = re.compile(r"^[\[\<【]\s*(.{1,20}?)\s*[\]\>】]\s*$")
# 조리 단계 줄("1.", "1 )", "(1)"). 번호 뒤에 공백이나 줄끝이 와야 한다 —
# 이걸 빼면 "(1.5인분 기준)" 의 "1." 을 단계로 보고 재료 목록을 끊어버린다.
RE_STEP_NUM = re.compile(r"^\(?\d{1,2}\s*[.)\]](\s|$)")
RE_STEP_HEADER = re.compile(
    r"^[\[\<【]?\s*(재료\s*준비|조리\s*순서|조리\s*과정|조리\s*방법|조리법|"
    r"만드는\s*(법|방법)|레시피\s*순서|순서|과정|요리\s*순서|팁|포인트|주의사항)"
    r"\s*[\]\>】]?\s*$"
)
# 재료가 아니라 분량/도구 안내인 줄
RE_META = re.compile(r"(인분|기준|계량|조리\s*도구|소요\s*시간|난이도|조리\s*시간|보관|유통기한)")
# 재료 목록 사이에 낀 제목 줄("감자탕 레시피"). 분량이 없을 때만 버린다.
RE_TITLE_LINE = re.compile(r"(레시피|만드는\s*(법|방법)|끓이는\s*방법|만들기)\s*$")
RE_AMOUNT_COLON = re.compile(r"^(?P<name>[^:：]{1,40})\s*[:：]\s*(?P<amount>.+)$")
# 콜론이 없을 때 뒤에 붙은 분량을 떼어낸다: "수박껍질 300g", "팽이버섯 조금"
#
# 세 갈래로 나눠 본다. 예전에는 "이름 공백 숫자 단위" 한 갈래뿐이라 아래를 놓쳤고,
# 이름과 분량이 한 덩어리로 DB 에 들어가 화면에 "양파 250 / 분량 미표기" 로 떴다.
#
#   1) 단위가 붙은 분량 — 공백이 없어도 받는다. "무2kg" "수박껍질 300g"
#   2) 단위 없는 맨숫자 — 공백이 있을 때만 받는다. "양파 250"
#      공백까지 없으면("비타500") 제품명인지 분량인지 가릴 근거가 없어 건드리지 않는다.
#   3) 분량을 말로 적은 것 — "팽이버섯 조금"
#
# 단위 목록은 긴 것을 앞에 둔다(kg 이 g 보다, 봉지 가 봉 보다). 뒤에 두면 짧은 쪽이
# 먼저 걸려 "2kg" 이 "2k"+"g" 처럼 잘린다.
RE_AMOUNT_NOCOLON = re.compile(
    r"^(?P<name>.+?)"
    r"(?:"
    r"\s*(?P<amount>(?:약\s*)?\d+(?:[./~-]\d+)*\s*"
    r"(?:kg|g|mL|ml|L|l|T|t|개|장|줄|모|대|쪽|컵|숟가락|스푼|큰술|작은술|마리"
    r"|봉지|봉|팩|캔|알|톨|단|포기|통|송이|줌|조각|인분)"
    r"(?:\s*\([^)]*\))?)"
    r"|\s+(?P<bare>(?:약\s*)?\d+(?:[./~-]\d+)*)"
    r"|\s+(?P<word>조금|약간|넉넉히|적당량|한\s*줌|취향껏|기호에\s*맞게)"
    r")$"
)


class ArticleText(HTMLParser):
    """본문 div(contents_style) 안의 텍스트만 줄 단위로 모은다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.capturing = False
        self.depth = 0
        self.drop = 0
        self.parts = []
        self.done = False

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        if not self.capturing:
            if tag == "div":
                cls = dict(attrs).get("class") or ""
                if "contents_style" in cls:
                    self.capturing = True
                    self.depth = 1
            return
        if tag in DROP_TAGS:
            self.drop += 1
            return
        if tag == "div":
            self.depth += 1
        if tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if not self.capturing or self.done:
            return
        if tag in DROP_TAGS:
            self.drop = max(0, self.drop - 1)
            return
        if tag in BLOCK_TAGS:
            self.parts.append("\n")
        if tag == "div":
            self.depth -= 1
            if self.depth <= 0:
                self.done = True
                self.capturing = False

    def handle_data(self, data):
        if self.capturing and not self.drop and not self.done:
            self.parts.append(data)

    def lines(self):
        text = "".join(self.parts).replace("​", "").replace("\xa0", " ")
        out = []
        for raw in text.split("\n"):
            line = unicodedata.normalize("NFC", re.sub(r"\s+", " ", raw)).strip()
            if not line:
                continue
            if any(j in line for j in JUNK):
                continue
            out.append(line)
        return out


def read_html(post_id):
    path = CACHE / ("%d.html.gz" % post_id)
    if not path.exists():
        return None
    return gzip.decompress(path.read_bytes()).decode("utf-8", errors="replace")


def get_published(html):
    """글 작성일(YYYY-MM-DD). 영상과 짝지을 때 날짜 근접도로 쓴다."""
    for pat in (r'property="article:published_time"\s+content="([^"]+)"',
                r'"datePublished"\s*:\s*"([^"]+)"'):
        m = re.search(pat, html)
        if m:
            return m.group(1)[:10]
    return ""


def get_title(html):
    m = re.search(r'<meta property="og:title" content="([^"]*)"', html)
    if not m:
        m = re.search(r"<title>([^<]*)</title>", html)
    if not m:
        return ""
    return unicodedata.normalize("NFC", unescape(m.group(1))).strip()


# '집에서 만드는' 류의 수식어. 요리 이름이 아니므로 떼어낸다.
MODIFIER = {
    "집에서", "전문점", "초간단", "간단한", "쉬운", "진짜", "그냥", "이런", "맛집",
    "유명", "정말", "완전", "최고", "황금", "인생", "만능", "기본", "옛날", "시골",
    "우리", "아주", "매우", "제일", "가장", "새로운", "특별한", "맛있는", "고소한",
    "매콤한", "달콤한", "얼큰한", "시원한", "바로", "직접", "혼자", "누구나",
    "요즘", "요리", "초보자도", "실패없는", "훨씬", "더", "한번", "이번",
    "만들", "만드는", "만들어", "만들어먹는", "끓이는", "먹는", "먹을", "해먹는",
    "하는", "있는", "없는", "넣는", "쓰는", "사용하는", "유행하는", "남은", "쉽게",
    "없이", "집에", "만든", "먹으면", "넣어", "합쳐서", "섞어서", "이용해서",
    "활용한", "활용해", "빼고", "안쓰고", "그대로", "이렇게", "제대로",
}
# 조사/어미로 끝나는 어절은 요리 이름이 아니다("제티로", "칼국수집에서", "초보자도").
RE_PARTICLE_END = re.compile(r"(는|은|던|도|로|으로|에서|에게|와|과|의|만|까지|부터|보다|처럼)$")
# '황금레시피' 같은 관용구에서 요리 이름 뒤에 붙는 말
TRAILING_NOISE = {"황금", "초간단", "간단", "특급", "비법", "기본", "정통", "찐"}


def guess_dish(title):
    """
    제목에서 요리 이름을 추정한다.

    유튜브 매칭의 보조 신호일 뿐이다 — 주 경로는 고정 댓글 링크고, 제목 매칭도
    제목 전체를 비교한다. 여기서 나온 값은 '맞으면 가산점' 정도라 조금 틀려도
    잘못된 매칭을 만들지 않는다.

    '... 쪽파 겉절이 만드는 방법!' -> '쪽파 겉절이'
    '고깃집 된장찌개 레시피, ...'  -> '고깃집 된장찌개'
    """
    t = re.sub(r"\(\s*(?:feat|Feat|FEAT)[^)]*\)", " ", title)
    for seg in re.split(r"[,.!?·|]|\(|\)", t):
        seg = seg.strip()
        if not seg:
            continue
        m = re.search(r"^(?P<head>.*?)\s*(레시피|만드는\s*(법|방법)|끓이는\s*방법|만들기|담그는\s*법)", seg)
        if not m:
            continue
        words = [w for w in m.group("head").split() if w]
        while words and words[-1] in TRAILING_NOISE:
            words.pop()
        if not words:
            continue
        keep = [w for w in words
                if len(w) > 1 and w not in MODIFIER and not RE_PARTICLE_END.search(w)]
        # 다 걸러졌으면 거르기 전 값으로 돌아간다 — 빈 문자열보다는 낫다.
        pick = (keep or words)[-2:]
        return " ".join(pick)
    return ""


def extract_ingredients(lines):
    """
    (섹션명, 재료줄) 목록과 분량 기준 메모를 돌려준다.

    재료 블록을 하나만 보고 끝내지 않는다. '매운 양념 막창 재료' 와
    '데리야끼 막창 재료' 처럼 한 글에 버전이 둘인 경우가 있어서, 재료 머리글이
    나올 때마다 블록을 새로 연다. 머리글 앞의 수식어가 곧 섹션 이름이 된다.
    """
    rows, notes = [], []
    i, n = 0, len(lines)

    while i < n:
        head = RE_ING_HEADER.match(lines[i])
        if not head:
            i += 1
            continue

        section = (head.group("prefix") or "").strip()
        if head.group("note"):
            notes.append(head.group("note").strip())
        i += 1

        while i < n:
            line = lines[i]
            if RE_STEP_NUM.match(line) or RE_STEP_HEADER.match(line):
                break
            if RE_ING_HEADER.match(line):     # 다음 재료 블록이 시작됐다
                break
            # [순댓국] 처럼 재료를 묶는 소제목이면 섹션만 바꾸고 계속 읽는다.
            m = RE_SECTION_HEADER.match(line)
            if m:
                section = m.group(1)
                i += 1
                continue
            if line.startswith("(") and line.endswith(")"):
                notes.append(line.strip("()").strip())
                i += 1
                continue
            if RE_META.search(line) and not RE_AMOUNT_COLON.match(line):
                notes.append(line)
                i += 1
                continue
            # 재료 목록이 끝나고 설명 문단이 다시 시작되면 끊는다.
            if len(line) > 45 and ":" not in line and "：" not in line:
                break
            if RE_TITLE_LINE.search(line) and not RE_AMOUNT_COLON.match(line):
                i += 1
                continue
            rows.append((section, line))
            i += 1

    if not rows:
        rows, extra = extract_without_header(lines)
        notes += extra

    # 같은 재료가 블록마다 반복되는 글이 있다. 섹션까지 같을 때만 중복으로 본다.
    seen, deduped = set(), []
    for section, line in rows:
        if (section, line) in seen:
            continue
        seen.add((section, line))
        deduped.append((section, line))

    return deduped, " / ".join(dict.fromkeys(notes))


def extract_without_header(lines):
    """
    '재료' 머리글이 아예 없는 글을 위한 폴백.

    설렁탕 글처럼 [사골국] [차돌탕] 같은 소제목 아래로 재료가 바로 나열되는
    경우가 있다. 첫 소제목부터 첫 조리 단계 직전까지를 재료 구간으로 본다.
    """
    rows, notes, section = [], [], ""
    started = False

    for line in lines:
        if RE_STEP_NUM.match(line) or RE_STEP_HEADER.match(line):
            break
        m = RE_SECTION_HEADER.match(line)
        if m:
            section, started = m.group(1), True
            continue
        if not started:
            continue
        if line == section or RE_TITLE_LINE.search(line):
            continue        # 소제목이 본문에 한 번 더 반복된 줄
        if line.startswith("(") and line.endswith(")"):
            notes.append(line.strip("()").strip())
            continue
        if RE_META.search(line) and not RE_AMOUNT_COLON.match(line):
            notes.append(line)
            continue
        if len(line) > 45:
            break           # 설명 문단이 시작됐다
        rows.append((section, line))

    return rows, notes


def split_amount(line):
    m = RE_AMOUNT_COLON.match(line) or RE_AMOUNT_NOCOLON.match(line)
    if m:
        groups = m.groupdict()
        # 콜론 쪽은 amount 하나뿐이고, 콜론 없는 쪽은 세 갈래 중 하나만 잡힌다.
        name = m.group("name")
        amount = groups.get("amount") or groups.get("bare") or groups.get("word") or ""
    else:
        name, amount = line, ""
    # 줄 끝에 남은 쉼표/가운뎃점("대파 : 2대,")을 떼어낸다.
    return name.strip().strip(",·.").strip(), amount.strip().strip(",·").strip()


def main():
    OUT.mkdir(exist_ok=True)
    ids = sorted(int(p.name.split(".")[0]) for p in CACHE.glob("*.html.gz"))
    if not ids:
        print("cache/ 가 비어 있다. 먼저 fetch_posts.py 를 돌려라.", file=sys.stderr)
        return 1

    recipes, ingredients, report = [], [], []

    for post_id in ids:
        html = read_html(post_id)
        if not html:
            continue
        title = get_title(html)
        parser = ArticleText()
        parser.feed(html)
        lines = parser.lines()
        rows, notes = extract_ingredients(lines)

        recipes.append({
            "post_id": post_id,
            "url": "https://chef-choice.tistory.com/%d" % post_id,
            "title": title,
            "published_at": get_published(html),
            "dish": guess_dish(title),
            "servings_note": notes,
            "ingredient_count": len(rows),
            "youtube_url": "",
            "youtube_title": "",
            "match_score": "",
        })

        for seq, (section, raw) in enumerate(rows, 1):
            name, amount = split_amount(raw)
            ingredients.append({
                "post_id": post_id,
                "seq": seq,
                "section": section,
                "name": name,
                "amount_text": amount,
                "raw": raw,
            })

        if not rows:
            has_header = any(RE_ING_HEADER.match(l) for l in lines)
            report.append({
                "post_id": post_id,
                "url": "https://chef-choice.tistory.com/%d" % post_id,
                "title": title,
                "reason": "재료줄 0개" if has_header else "재료 머리글 없음",
                "first_lines": " | ".join(lines[:8])[:400],
            })

    def write(name, rows, fields):
        with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)

    write("recipes.csv", recipes,
          ["post_id", "url", "title", "published_at", "dish", "servings_note",
           "ingredient_count", "youtube_url", "youtube_title", "match_score"])
    write("ingredients.csv", ingredients,
          ["post_id", "seq", "section", "name", "amount_text", "raw"])
    write("parse_report.csv", report,
          ["post_id", "url", "title", "reason", "first_lines"])

    ok = sum(1 for r in recipes if r["ingredient_count"] > 0)
    pct = ok * 100 // max(1, len(recipes))
    print("글 %d개 / 재료 뽑힌 글 %d개 (%d%%) / 재료줄 %d개" % (len(recipes), ok, pct, len(ingredients)))
    print("재료 못 찾은 글 %d개 -> out/parse_report.csv" % len(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
