#!/usr/bin/env python3
"""
재료 분량을 그램으로 환산해 DB 에 넣을 CSV 를 만든다.

  python convert_grams.py

  out/recipe_ingredients.csv   가격 추적 36종만, amount_gram 채워서
  out/convert_report.csv       환산 못 한 줄 — 표에 값을 더할지 판단할 대상

환산 규칙은 standard_weights.csv 에 있다. 코드가 아니라 표라서 값이 미심쩍으면
그 파일만 고치고 다시 돌리면 된다.

분량 표기가 제각각이라 우선순위를 둔다.
  1. 문자열 어디든 g/kg 가 있으면 그걸 쓴다 — 가장 믿을 만하다.
     "2숟가락 (약 30g)" 처럼 괄호 안에 있어도 잡는다.
  2. ml/L 은 1ml=1g 로 본다. 36종 중에는 거의 없다(물·육수는 추적 대상이 아니다).
  3. 나머지는 <수량><단위> 를 찾아 표에서 곱한다. "1/4개", "2~3개", "한 줌",
     "크게 3숟가락" 같은 표기를 모두 받는다.

품목 매칭은 복합명사의 뒤가 핵심어라는 점을 쓴다 — '깐마늘', '다진마늘' 은
모두 '마늘' 로 본다. 별칭이 겹칠 때는 긴 것부터 보므로 '배추'가 '배'로
잘못 잡히지 않는다.
"""
import csv
import io
import re
import sys
import unicodedata
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).parent
OUT = ROOT / "out"
CATALOG = ROOT.parent.parent / "frontend" / "src" / "lib" / "produceCatalog.ts"
WEIGHTS = ROOT / "standard_weights.csv"

RE_CATALOG = re.compile(
    r"itemId: '([^']+)', name: '([^']+)', category: '([^']+)', varieties: \[([^\]]*)\]"
)
RE_GRAM = re.compile(r"(\d+(?:\.\d+)?(?:\s*[~\-]\s*\d+(?:\.\d+)?)?)\s*(kg|g)(?![a-zA-Z가-힣])")
RE_ML = re.compile(r"(\d+(?:\.\d+)?(?:\s*[~\-]\s*\d+(?:\.\d+)?)?)\s*(ml|mL|L|리터)(?![a-zA-Z가-힣])")

# 수량 앞에 붙는 한글 수사. '반' 은 1/2 이다.
KOREAN_NUM = {
    "반": 0.5, "한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6,
    "일곱": 7, "여덟": 8, "아홉": 9, "열": 10, "한두": 1.5, "두세": 2.5,
    "서너": 3.5, "두어": 2, "몇": 2,
}
# 분량을 키우거나 줄이는 수식어. 값은 건드리지 않고 기록만 한다 —
# '크게 3숟가락' 을 몇 배로 볼지는 근거가 없다.
RE_MODIFIER = re.compile(r"(크게|큰|작은|소|대|듬뿍|수북이|넉넉히|약간|약)\s*")


def to_number(tok):
    """'1/2' -> 0.5, '2~3' -> 2.5, '1.5' -> 1.5"""
    tok = tok.replace(" ", "")
    if not tok:
        return None
    try:
        if "/" in tok:
            a, b = tok.split("/", 1)
            return float(a) / float(b) if float(b) else None
        if "~" in tok or "-" in tok:
            nums = [float(p) for p in re.split(r"[~\-]", tok) if p]
            return sum(nums) / len(nums) if nums else None
        return float(tok)
    except (ValueError, ZeroDivisionError):
        return None


def load_catalog():
    """(별칭, item_id, 품목명) 목록. 긴 별칭부터 정렬해 둔다."""
    src = CATALOG.read_text(encoding="utf-8")
    alias = []
    for m in RE_CATALOG.finditer(src):
        iid, name, _, var = m.groups()
        names = [name] + [v.strip().strip("'") for v in var.split(",") if v.strip()]
        for a in names:
            alias.append((a.replace(" ", ""), iid, name))
    alias.sort(key=lambda x: -len(x[0]))
    if not alias:
        raise SystemExit(f"품목 사전을 읽지 못했다: {CATALOG}")
    return alias


def load_weights():
    """{(item_id, 단위): 그램}"""
    table = {}
    with WEIGHTS.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            table[(row["item_id"], row["unit"])] = float(row["grams"])
    if not table:
        raise SystemExit(f"표준중량표가 비었다: {WEIGHTS}")
    return table


def match_item(name, alias):
    """'깐마늘' -> garlic. 복합명사는 뒤가 핵심어다."""
    n = unicodedata.normalize("NFC", name or "").replace(" ", "")
    for a, iid, item_name in alias:
        if n == a or n.endswith(a):
            return iid, item_name
    return None, None


def find_qty_unit(text, item_id, table, units_re):
    """<수량><단위> 를 찾아 (그램, 수량, 단위) 로 돌려준다."""
    for m in units_re.finditer(text):
        # 정규식이 '숟 가락' 도 잡으므로 표를 찾기 전에 공백을 없앤다.
        unit = m.group("unit").replace(" ", "")
        per = table.get((item_id, unit))
        if per is None:
            continue        # 이 품목에 이 단위는 표에 없다
        head = text[:m.start()]
        head = RE_MODIFIER.sub("", head).strip()
        qty = None
        num = re.search(r"(\d+(?:\.\d+)?(?:\s*[/~\-]\s*\d+(?:\.\d+)?)?)\s*$", head)
        if num:
            qty = to_number(num.group(1))
        else:
            kw = re.search(r"(반|한두|두세|서너|두어|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|몇)\s*$", head)
            if kw:
                qty = KOREAN_NUM.get(kw.group(1))
            elif head == "":
                qty = 1.0       # 단위만 있으면 1로 본다 ("줌", "대")
        if qty:
            return round(per * qty, 1), qty, unit
    return None, None, None


# 'T'(테이블스푼)/'t'(티스푼) 표기를 한글 단위로 바꾼다. 한 글자라 단위 목록에
# 넣으면 엉뚱한 곳에 걸려서, 숫자 뒤에 붙은 경우만 미리 치환한다.
RE_TSP = re.compile(r"(?<=\d)\s*T(?![a-zA-Z가-힣])")
RE_TEASPOON = re.compile(r"(?<=\d)\s*t(?![a-zA-Z가-힣])")


def convert(item_id, text, table, units_re):
    """(그램, 방법, 비고). 못 하면 (None, 이유, 비고)."""
    t = unicodedata.normalize("NFC", text or "").strip()
    if not t:
        return None, "분량없음", ""
    t = RE_TEASPOON.sub("작은술", RE_TSP.sub("큰술", t))

    note = ""
    mod = RE_MODIFIER.search(t)
    if mod:
        note = f"수식어 '{mod.group(1)}' 무시"

    m = RE_GRAM.search(t)
    if m:
        n = to_number(m.group(1))
        if n is not None:
            return round(n * (1000 if m.group(2) == "kg" else 1), 1), "g직접", note

    m = RE_ML.search(t)
    if m:
        n = to_number(m.group(1))
        if n is not None:
            mult = 1000 if m.group(2) in ("L", "리터") else 1
            return round(n * mult, 1), "ml환산", (note + " 1ml=1g 로 봄").strip()

    # 괄호 밖을 먼저 보고, 없으면 괄호 안을 본다.
    outside = re.sub(r"\([^)]*\)", " ", t)
    for part in (outside, t):
        g, qty, unit = find_qty_unit(part, item_id, table, units_re)
        if g is not None:
            return g, f"표({unit})", note

    if re.search(r"(조금|약간|적당량|넉넉히|취향|기호|많이|듬뿍)", t):
        return None, "모호", ""
    return None, "표에없음", ""


RE_UNIVERSAL_UNIT = re.compile(
    r"(?P<unit>큰술|작은술|티스푼|숟가락|스푼|종이컵|컵|개|알|모|장|마리|봉|팩|캔|줄|조각|공기|줌|톨|쪽|국자|T(?![a-zA-Z가-힣])|t(?![a-zA-Z가-힣]))"
)
# 36종 밖 재료(조미료 등)의 공통 환산 — 품목별 밀도표 없이 15/5/180 으로 본다.
# 액체 15ml 를 15g 으로 보는 셈이라 g 이든 ml 든 같은 숫자다.
UNIVERSAL_GRAMS = {"숟가락": 15, "큰술": 15, "스푼": 15, "T": 15,
                   "작은술": 5, "티스푼": 5, "t": 5,
                   "컵": 180, "종이컵": 180, "국자": 60}
PIECE_UNITS = {"개", "알", "모", "장", "마리", "봉", "팩", "캔", "줄", "조각", "공기", "줌", "톨", "쪽"}


def convert_universal(text, grams_per_piece=None):
    """
    36종 밖 재료의 분량을 g(=ml)으로 바꾼다. 규칙은 하나다:
      g/kg, ml/L  그대로 (1ml = 1g)
      1숟가락(큰술·스푼·T) = 15,  1티스푼(작은술·t) = 5,  종이컵 = 180
      개·모·장·마리… = grams_per_piece (단가표에 개당 무게가 있을 때만)
    못 바꾸면 None — 0 은 "모름"과 구분이 안 되니 쓰지 않는다.
    """
    t = unicodedata.normalize("NFC", text or "").strip()
    if not t:
        return None
    m = RE_GRAM.search(t)
    if m:
        n = to_number(m.group(1))
        return None if n is None else round(n * (1000 if m.group(2) == "kg" else 1), 1)
    m = RE_ML.search(t)
    if m:
        n = to_number(m.group(1))
        return None if n is None else round(n * (1000 if m.group(2) in ("L", "리터") else 1), 1)
    # 괄호 밖을 먼저 본다 — "2숟가락 (약 1대)" 에서 앞이 기준이다
    for part in (re.sub(r"\([^)]*\)", " ", t), t):
        for um in RE_UNIVERSAL_UNIT.finditer(part):
            unit = um.group("unit")
            per = UNIVERSAL_GRAMS.get(unit)
            if per is None:
                if unit in PIECE_UNITS and grams_per_piece:
                    per = float(grams_per_piece)
                else:
                    continue
            head = RE_MODIFIER.sub("", part[:um.start()]).strip()
            num = re.search(r"(\d+(?:\.\d+)?(?:\s*[/~\-]\s*\d+(?:\.\d+)?)?)\s*$", head)
            if num:
                qty = to_number(num.group(1))
            else:
                kw = re.search(r"(반|한두|두세|서너|두어|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|몇)\s*$", head)
                qty = KOREAN_NUM.get(kw.group(1)) if kw else (1.0 if head == "" else None)
            if qty:
                return round(per * qty, 1)
    return None


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="ingredients.csv", help="out/ 안의 입력 파일")
    ap.add_argument("--output", default="recipe_ingredients.csv")
    ap.add_argument("--report", default="convert_report.csv")
    ap.add_argument("--id-cols", default="post_id,seq,section",
                    help="그대로 옮길 식별 컬럼. 다른 출처를 붙일 때 바꾼다")
    args = ap.parse_args()

    alias = load_catalog()
    table = load_weights()
    units = sorted({u for _, u in table}, key=len, reverse=True)
    # 글자 사이 공백을 허용한다 — 블로그에 '3숟 가락' 같은 오타가 있다.
    loose = [r"\s*".join(map(re.escape, u)) for u in units]
    units_re = re.compile(r"(?P<unit>%s)" % "|".join(loose))

    src = OUT / args.input
    if not src.exists():
        print(f"{src} 가 없다. 먼저 추출 스크립트를 돌려라.", file=sys.stderr)
        return 1

    id_cols = [c.strip() for c in args.id_cols.split(",") if c.strip()]
    rows = list(csv.DictReader(io.open(src, encoding="utf-8-sig")))
    if rows and not set(id_cols) <= set(rows[0]):
        missing = sorted(set(id_cols) - set(rows[0]))
        print(f"입력에 없는 식별 컬럼: {missing}", file=sys.stderr)
        return 1

    out_rows, report = [], []
    stats = {"g직접": 0, "ml환산": 0, "표": 0, "분량없음": 0, "모호": 0, "표에없음": 0}

    for r in rows:
        item_id, item_name = match_item(r["name"], alias)
        if not item_id:
            continue        # 조미료 등 가격 추적 대상이 아닌 재료
        grams, method, note = convert(item_id, r["amount_text"], table, units_re)
        key = "표" if method.startswith("표(") else method
        stats[key] = stats.get(key, 0) + 1

        row = {c: r[c] for c in id_cols}
        row.update({
            "item_id": item_id,
            "item_name": item_name,
            "ingredient_name": r["name"],
            "amount_text": r["amount_text"],
            "amount_gram": "" if grams is None else grams,
            "quantity_kg": "" if grams is None else round(grams / 1000, 4),
            "convert_method": method,
            "note": note,
        })
        out_rows.append(row)
        if grams is None:
            report.append({
                "id": r[id_cols[0]], "item_name": item_name,
                "ingredient_name": r["name"], "amount_text": r["amount_text"],
                "reason": method,
            })

    def write(name, data, fields):
        with (OUT / name).open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(data)

    write(args.output, out_rows,
          id_cols + ["item_id", "item_name", "ingredient_name", "amount_text",
                     "amount_gram", "quantity_kg", "convert_method", "note"])
    write(args.report, report,
          ["id", "item_name", "ingredient_name", "amount_text", "reason"])

    total = len(out_rows)
    done = sum(1 for x in out_rows if x["amount_gram"] != "")
    key = id_cols[0]
    groups = {x[key] for x in out_rows}
    full = {g for g in groups
            if all(x["amount_gram"] != "" for x in out_rows if x[key] == g)}
    print(f"추적 36종 재료 {total}줄 중 {done}줄 환산 ({done * 100 // max(1, total)}%)")
    for k in ("g직접", "표", "ml환산", "분량없음", "모호", "표에없음"):
        if stats.get(k):
            print(f"  {k:<8} {stats[k]:>5}")
    print(f"레시피 {len(groups)}개 중 {len(full)}개는 추적 재료가 전부 환산됨 "
          f"({len(full) * 100 // max(1, len(groups))}%)")
    print(f"환산 실패 {len(report)}줄 -> out/{args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
