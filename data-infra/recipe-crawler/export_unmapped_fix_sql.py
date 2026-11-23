#!/usr/bin/env python3
"""미연결 재료(가격 "—") 정리 -> Flyway 마이그레이션 V20__price_unmapped_ingredients.sql.

레시피 상세의 재료비 열이 "—" 로 뜨는 줄을 없앤다. 원인은 네 가지였다.

  1. 미연결   product_id·staple_id 가 둘 다 NULL. 시드가 이름이 **정확히 같은** 단가표 항목에만
              붙였기 때문이다 — '불고기용 앞다리살' 은 '앞다리살' 에 안 붙었다. 1,796줄 · 1,075종.
              미연결 줄은 시드가 그램도 계산하지 않아서 "500g" 이라고 적혀 있어도 amount_gram 이 NULL 이다.
  2. 참깨     36종 중 참깨(sesame)는 프론트 품목 사전(produceCatalog.ts)에서 빠져 itemId 가 버려진다.
              시세 파이프라인도 참깨를 수집하지 않아 시세도 단가도 없으니 "—". 단가표의 '통깨' 와
              한 항목으로 합친다 — 줄을 통깨로 옮기고, 통깨 단가를 1kg 30,000원(지정)으로, 별칭에 '참깨'.
  3. 단가 NULL V17 이 넣은 매실청·까나리액젓·메이플시럽.
  4. 조리도구  분량이 없어 재료비가 NULL. 0원짜리 기본 분량을 준다.

입력
  unmapped_ingredients.csv  라벨 -> 대상. 1,075종을 사람이 하나씩 정했다(규칙 추론 없음).
      target  S:<단가표 이름>  기존 또는 신규 부재료
              P:<product_code> 36종 품목
              W                물(0원) — 뜨거운 물, 면수, 고기 삶은 물 …
              T                조리도구(0원) — 종이호일, 김발, 온도계 …
              M                조리중간재(0원) — 양념장·전분물처럼 같은 글의 다른 재료로 만드는 것.
                               단가를 매기면 재료비가 두 번 들어간다.
              X                재료가 아닌 줄 — 파서가 재료 칸에서 긁은 질문·각주·소제목. 지운다.
      label@<source_ref>        같은 라벨이라도 그 글에서만 대상을 바꾼다 ('면' 은 대부분 중화면,
                               열무물김치 글(728)에서는 냉면).
      new_label / amount_text / amount_gram  라벨에 분량이 붙어 들어온 줄 등을 바로잡는다.
  unmapped_staples.csv      신규 부재료의 개당 무게와 기본 분량(원문에 분량이 없을 때).
  out/unmapped_staple_prices.csv  신규 부재료 단가. 온라인 판매가를 품목당 3건 이상 1kg(1L) 단가로
                               환산해 이상치(중앙값의 2배 초과·절반 미만)를 빼고 평균했다. 근거 목록 포함.
  --snapshot                현재 DB 의 재료 줄(아래 명령으로 뽑는다). 병합·그램 계산의 기준이다.

      docker exec -e PGPASSWORD=... nongdam-postgres psql -U nongdam -d nongdam_db -Atc \\
        "copy (select r.source_ref, ri.sort_order, ri.label, ri.amount_text, ri.amount_gram,
                      p.product_code, s.name, s.grams_per_piece
                 from recipe_ingredients ri join recipes r using (recipe_id)
                 left join products p using (product_id) left join staple_items s using (staple_id))
         to stdout with csv header" > snapshot.csv

실행
  python export_unmapped_fix_sql.py --snapshot snapshot.csv [--out <경로>]

생성되는 SQL 은 모든 UPDATE·DELETE 에 (글 번호, 줄 순서, 원래 라벨, 미연결 상태) 가드를 건다.
운영 DB 가 스냅숏과 조금 달라도 엉뚱한 줄을 건드리지 않고, 해당 줄만 건너뛴다.
"""
import argparse
import csv
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from convert_grams import (  # noqa: E402
    KOREAN_NUM,
    RE_MODIFIER,
    convert,
    convert_universal,
    load_weights,
    to_number,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).parent
OUT = ROOT / "out"
DEFAULT_OUT = (ROOT.parent.parent / "backend" / "src" / "main" / "resources" / "db" / "migration"
               / "V20__price_unmapped_ingredients.sql")

WATER, TOOL, INTERMEDIATE = "물", "조리도구", "조리중간재"
SESAME_CODE, SESAME_STAPLE = "sesame", "통깨"

# 기존 단가표 항목 가운데 개당 무게가 비어 있는데 이번에 붙는 줄이 '10개'·'5마리' 로 적힌 것.
# 그램 계산에만 쓰고 DB 의 grams_per_piece 는 건드리지 않는다(다른 줄의 의미가 바뀌지 않게).
PIECE_OVERRIDE = {"떡": 12, "소세지": 15, "새우": 15, "칼국수면": 200, "파스타면": 100, "라면스프": 10}

# 이번에 붙는 줄이 분량 미표기인데 V18 기본 분량표에 없던 기존 항목.
EXISTING_DEFAULTS = {
    "카레가루": (15, "1숟가락"), "메이플시럽": (15, "1숟가락"), "순두부": (350, "1봉"),
    "마늘가루": (2, "약간(2g)"), "양지": (200, "200g"),
}

# convert_universal 이 모르는 개수 단위. 신규 부재료 대부분이 이런 단위로 적혀 있다.
RE_EXTRA_UNIT = re.compile(r"(?P<unit>인분|블럭|덩이|점|병|뿌리|샷|판|스틱|봉지|대)")


def nfc(text):
    return unicodedata.normalize("NFC", text or "").strip()


def key(text):
    """V15 와 같은 기준 — 공백을 뺀 이름이 같으면 같은 재료다."""
    return re.sub(r"\s", "", nfc(text))


def q(value):
    if value is None or value == "":
        return "NULL"
    return "'" + str(value).replace("'", "''") + "'"


def num(value):
    if value is None:
        return "NULL"
    value = round(float(value), 2)
    return str(int(value)) if value == int(value) else f"{value:.2f}".rstrip("0")


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def grams_extra(text, gpp):
    """'2블럭', '1인분', '3덩이' 처럼 공통 표에 없는 개수 단위. 개당 무게가 있어야 한다."""
    if not gpp:
        return None
    part = re.sub(r"\([^)]*\)", " ", text)
    for m in RE_EXTRA_UNIT.finditer(part):
        head = RE_MODIFIER.sub("", part[:m.start()]).strip()
        n = re.search(r"(\d+(?:\.\d+)?(?:\s*[/~\-]\s*\d+(?:\.\d+)?)?)\s*$", head)
        if n:
            qty = to_number(n.group(1))
        else:
            kw = re.search(r"(반|한두|두세|서너|두어|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|몇)\s*$", head)
            qty = KOREAN_NUM.get(kw.group(1)) if kw else (1.0 if head == "" else None)
        if qty:
            return round(float(gpp) * qty, 1)
    return None


def grams_staple(text, gpp):
    """부재료 분량 -> 그램(ml). '180ml + 100ml' 처럼 합쳐진 표기는 모두 읽힐 때만 더한다."""
    t = nfc(text)
    if not t:
        return None
    if "+" in t:
        parts = [p.strip() for p in t.split("+") if p.strip()]
        values = [grams_staple(p, gpp) for p in parts]
        if parts and all(v is not None for v in values):
            return round(sum(values), 1)
    g = convert_universal(t, gpp)
    if g is None:
        g = grams_extra(t, gpp)
    return g if g and g > 0 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--report", default=str(OUT / "unmapped_fix_report.csv"))
    ap.add_argument("--prices", default=str(OUT / "unmapped_staple_prices.csv"))
    args = ap.parse_args()

    snapshot = read_csv(args.snapshot)
    mapping = read_csv(ROOT / "unmapped_ingredients.csv")
    specs = {r["name"]: r for r in read_csv(ROOT / "unmapped_staples.csv")}
    prices = {r["name"]: r for r in read_csv(args.prices)}

    existing = {}                          # 단가표 이름 -> 개당 무게
    for r in snapshot:
        if r["name"]:
            existing.setdefault(r["name"], r["grams_per_piece"] or None)

    by_label, by_ref = {}, {}
    for r in mapping:
        label, _, ref = r["label"].partition("@")
        (by_ref.setdefault(ref, {}) if ref else by_label)[label] = r

    # --- 검산: 대상 이름이 전부 실재하는가, 신규 항목에 단가·명세가 다 있는가 --------------------
    new_names = set()
    for r in mapping:
        t = r["target"]
        if t.startswith("S:") and t[2:] not in existing:
            new_names.add(t[2:])
    errors = []
    for name in sorted(new_names):
        if name not in specs:
            errors.append(f"unmapped_staples.csv 에 없음: {name}")
        if name not in prices or not prices[name]["price_per_basis"].strip():
            errors.append(f"단가 없음: {name}")
    for name in specs:
        if name not in new_names:
            errors.append(f"쓰이지 않는 신규 항목: {name}")
    if errors:
        raise SystemExit("\n".join(errors))

    weights = load_weights()
    units = sorted({u for _, u in weights}, key=len, reverse=True)
    loose = "|".join(r"\s*".join(map(re.escape, u)) for u in units)
    units_re = re.compile(f"(?P<unit>{loose})")

    def gpp_of(name):
        if name in specs:
            return specs[name]["grams_per_piece"] or None
        return PIECE_OVERRIDE.get(name) or existing.get(name)

    # --- 줄 단위 결정 ---------------------------------------------------------------------------
    rows_by_recipe = defaultdict(list)
    for r in snapshot:
        rows_by_recipe[r["source_ref"]].append(r)

    changes, deletes, missing = [], [], []
    for r in snapshot:
        if r["product_code"] or r["name"]:
            continue
        m = by_ref.get(r["source_ref"], {}).get(r["label"]) or by_label.get(r["label"])
        if m is None:
            missing.append(r)
            continue
        t = m["target"]
        if t == "X":
            deletes.append(r)
            continue
        kind, target = ("P", t[2:]) if t.startswith("P:") else ("S", {
            "W": WATER, "T": TOOL, "M": INTERMEDIATE}.get(t, t[2:]))
        text = m["amount_text"] or r["amount_text"] or None
        if m["amount_gram"]:
            gram, how = float(m["amount_gram"]), "지정"
        elif r["amount_gram"]:
            gram, how = float(r["amount_gram"]), "원본"
        elif kind == "P":
            gram, how, _ = convert(target, text or "", weights, units_re)
            how = "환산" if gram else "기본분량"
        elif target == TOOL:
            gram, how = None, "기본분량"
        else:
            gram = grams_staple(text, gpp_of(target))
            how = "환산" if gram else "기본분량"
        changes.append({
            "source_ref": r["source_ref"], "sort_order": int(r["sort_order"]), "old_label": r["label"],
            "label": m["new_label"] or r["label"], "kind": kind, "target": target,
            "amount_text": text, "text_changed": bool(m["amount_text"]),
            "amount_gram": gram, "how": how, "old_text": r["amount_text"],
        })

    if missing:
        raise SystemExit("매핑에 없는 미연결 라벨: " + ", ".join(sorted({r["label"] for r in missing})))

    # --- 병합: 한 레시피에 같은 36종 품목은 한 줄(UNIQUE). 같은 부재료·같은 이름도 V15 규칙대로 한 줄 -----
    # 대표 줄 = 먼저 나온 줄. 그램은 아는 것만 더하고, 표기는 ' + ' 로 잇는다.
    merges = []                            # (대표 줄 dict, 흡수되는 변경 dict 목록)
    for ref, items in groupby_ref(changes).items():
        existing_rows = [r for r in rows_by_recipe[ref] if r["product_code"] or r["name"]]
        groups = defaultdict(list)
        for c in items:
            gkey = ("P", c["target"]) if c["kind"] == "P" else ("S", c["target"], key(c["label"]))
            groups[gkey].append(c)
        for gkey, members in groups.items():
            if gkey[0] == "P":
                anchor = next((r for r in existing_rows if r["product_code"] == gkey[1]), None)
            else:
                anchor = next((r for r in existing_rows
                               if r["name"] == gkey[1] and key(r["label"]) == gkey[2]), None)
            members.sort(key=lambda c: c["sort_order"])
            if anchor is None:
                if len(members) == 1:
                    continue
                head, rest = members[0], members[1:]
            else:
                head, rest = {"existing": anchor}, members
            merges.append((head, rest))

    absorbed = {id(c) for _, rest in merges for c in rest}
    for _, rest in merges:
        for c in rest:
            c["merged"] = True

    # --- SQL -------------------------------------------------------------------------------------
    L = []
    w = L.append
    w("-- =====================================================================================")
    w("-- V20. 재료비가 \"—\" 로 뜨는 재료 줄을 없앤다 (미연결 재료 연결 + 신규 부재료 단가)")
    w("--")
    w("-- 생성: data-infra/recipe-crawler/export_unmapped_fix_sql.py — 직접 고치지 말고 입력 CSV 를")
    w("-- 고쳐 다시 뽑는다(단, 운영에 적용된 뒤에는 체크섬이 고정되므로 새 버전으로).")
    w("--")
    stat = Counter(c["kind"] if c["target"] not in (WATER, TOOL, INTERMEDIATE) else c["target"]
                   for c in changes)
    w(f"-- 스냅숏 기준 미연결 {len(changes) + len(deletes):,}줄 처리")
    w(f"--   36종 품목에 연결        {stat['P']:>5,}줄")
    w(f"--   부재료(단가표)에 연결   {stat['S']:>5,}줄")
    w(f"--   물 · 조리도구 · 조리중간재 (0원) {stat[WATER]:,} · {stat[TOOL]:,} · {stat[INTERMEDIATE]:,}줄")
    w(f"--   재료가 아닌 줄 삭제     {len(deletes):>5,}줄 (질문·각주·소제목을 파서가 재료로 읽은 것)")
    w(f"--   같은 품목·같은 이름 병합 {len(absorbed):>5,}줄 → 대표 줄로 합침")
    how = Counter(c["how"] for c in changes)
    w(f"-- 그램: 원문 환산 {how['환산']:,} · 지정 {how['지정']:,} · 원래 있음 {how['원본']:,} · "
      f"기본 분량표(추정) {how['기본분량']:,}")
    w("--")
    w(f"-- 신규 부재료 {len(new_names)}종의 단가는 2026-09-23 온라인 판매가(다나와 가격비교 — 쿠팡·G마켓·11번가·")
    w("-- SSG 등의 최저가 — 와 마켓컬리·이마트몰 등)를 품목당 3건 이상 모아 1kg(1L) 단가로 환산하고,")
    w("-- 중앙값의 2배 초과·절반 미만을 뺀 평균이다. 지정값은 4종 — 동물성지방 5,350·곱창 26,550(레시피 사용 형태),")
    w("-- 냉이 10,000(비수기 조사가 과대). 참깨는 통깨로 통일하고 통깨를 30,000 으로 지정(6번).")
    w("-- 품목별 근거 상품·가격은 data-infra/recipe-crawler/out/unmapped_staple_prices.csv.")
    w("-- 관리자 단가표 화면에서 고치면 모든 레시피에 바로 반영된다(읽을 때 계산).")
    w("-- =====================================================================================")
    w("")

    # 1. 신규 부재료
    w("-- 1. 신규 부재료. 별칭은 이번에 붙는 원문 이름들이다 — 관리자 '다시 매핑'이 다음 수집분도 잡는다.")
    aliases = defaultdict(list)
    for r in mapping:
        t = r["target"]
        if t.startswith("S:") and t[2:] in new_names:
            label = (r["new_label"] or r["label"].partition("@")[0]).strip()
            if (key(label) != key(t[2:]) and not re.search(r"[()\[\]:;*?\"~]|또는|혹은| or ", label)
                    and key(label) not in {key(a) for a in aliases[t[2:]]}):
                aliases[t[2:]].append(label)
    w("INSERT INTO staple_items (name, aliases, price_basis, price_per_basis, grams_per_piece)")
    w("VALUES")
    vals = []
    for name in sorted(new_names):
        p, s = prices[name], specs[name]
        alias = ",".join(aliases[name])
        while len(alias) > 500:
            alias = alias.rsplit(",", 1)[0]
        vals.append(f"    ({q(name)}, {q(alias)}, {q(p['basis'].strip().upper())}, "
                    f"{int(round(float(p['price_per_basis'])))}, {num(s['grams_per_piece']) if s['grams_per_piece'] else 'NULL'})")
    vals.append(f"    ({q(INTERMEDIATE)}, NULL, 'KG', 0, NULL)")
    w(",\n".join(vals))
    w("ON CONFLICT (name) DO NOTHING;")
    w("")

    # 1-1. 단가 NULL 이던 기존 항목
    fill = [n for n in ("매실청", "까나리액젓", "메이플시럽") if n in prices]
    if fill:
        w("-- 1-1. V17 이 단가 없이 넣은 항목. 관리자가 이미 넣었으면(NOT NULL) 건드리지 않는다.")
        for n in fill:
            w(f"UPDATE staple_items SET price_per_basis = {int(round(float(prices[n]['price_per_basis'])))}, "
              f"updated_at = CURRENT_TIMESTAMP WHERE name = {q(n)} AND price_per_basis IS NULL;")
        w("")

    # 2. 기본 분량
    w("-- 2. 기본 분량(V18 과 같은 표). 원문에 분량이 없거나 환산할 수 없는 줄에만 읽을 때 적용되고")
    w("--    응답에 estimated = true 가 붙어 화면이 '추정'으로 표시한다.")
    w("INSERT INTO staple_default_amounts (staple_id, default_gram, default_text, note)")
    w("SELECT s.staple_id, v.gram, v.display, v.note")
    w("FROM (VALUES")
    dv = [f"    ({q(n)}, {num(specs[n]['default_gram'])}, {q(specs[n]['default_text'])}, 'V20')"
          for n in sorted(new_names)]
    dv += [f"    ({q(n)}, {g}, {q(t)}, 'V20 — 기존 항목, 기본 분량 누락')" for n, (g, t) in EXISTING_DEFAULTS.items()]
    dv.append(f"    ({q(INTERMEDIATE)}, 1, '위 재료로 만듦', 'V20 — 0원. 같은 글의 다른 재료로 만든다')")
    dv.append(f"    ({q(TOOL)}, 1, '필요', 'V20 — 0원. 재료가 아니라 도구')")
    w(",\n".join(dv))
    w(") AS v(name, gram, display, note)")
    w("JOIN staple_items s ON s.name = v.name")
    w("ON CONFLICT (staple_id) DO NOTHING;")
    w("")

    guard = ("ri.product_id IS NULL AND ri.staple_id IS NULL")

    # 3. 삭제
    w("-- 3. 재료가 아닌 줄을 지운다. 질문(\"~할까요?\"), 각주(\"* 블로그 하단 설명 참고\"), 소제목(\"솥밥:\") 등.")
    w("DELETE FROM recipe_ingredients ri")
    w("USING recipes r, (VALUES")
    w(",\n".join(f"    ({q(d['source_ref'])}, {d['sort_order']}, {q(d['label'])})" for d in deletes))
    w(") AS v(source_ref, sort_order, label)")
    w("WHERE r.recipe_id = ri.recipe_id AND r.source_name = 'CHEF_CHOICE_BLOG' AND r.source_ref = v.source_ref")
    w(f"  AND ri.sort_order = v.sort_order AND ri.label = v.label AND {guard};")
    w("")

    # 4. 병합
    if merges:
        w("-- 4. 병합. 한 레시피에 같은 36종 품목은 한 줄이어야 하고(uk_recipe_ingredients_recipe_product),")
        w("--    같은 부재료·같은 이름도 V15 규칙대로 한 줄로 합친다. 대표 줄 = 먼저 나온 줄.")
        w("--    그램은 아는 것만 더하고 표기는 ' + ' 로 잇는다. 흡수된 줄은 지운다.")
        for head, rest in merges:
            if "existing" in head:
                a = head["existing"]
                ref, so, base_gram, base_text = a["source_ref"], int(a["sort_order"]), \
                    (float(a["amount_gram"]) if a["amount_gram"] else None), a["amount_text"] or None
                anchor_guard = f"ri.label = {q(a['label'])}"
                set_label = None
            else:
                ref, so = head["source_ref"], head["sort_order"]
                base_gram, base_text = head["amount_gram"], head["amount_text"]
                anchor_guard = f"ri.label = {q(head['old_label'])} AND {guard}"
                set_label = head
            grams = [g for g in [base_gram] + [c["amount_gram"] for c in rest] if g]
            texts = [t for t in [base_text] + [c["amount_text"] for c in rest] if t]
            total = round(sum(grams), 1) if grams else None
            text = " + ".join(texts) if texts else None
            if text and len(text) > 100:
                text = text[:97] + "…"
            for c in rest:
                w(f"DELETE FROM recipe_ingredients ri USING recipes r WHERE r.recipe_id = ri.recipe_id "
                  f"AND r.source_ref = {q(c['source_ref'])} AND ri.sort_order = {c['sort_order']} "
                  f"AND ri.label = {q(c['old_label'])} AND {guard};")
            w(f"UPDATE recipe_ingredients ri SET amount_gram = {num(total)}, amount_text = {q(text)} "
              f"FROM recipes r WHERE r.recipe_id = ri.recipe_id AND r.source_ref = {q(ref)} "
              f"AND ri.sort_order = {so} AND {anchor_guard};")
            if set_label is not None:
                set_label["amount_gram"], set_label["amount_text"] = total, text
                set_label["text_changed"] = True
                set_label["how"] = set_label["how"] + "+병합"
        w("")

    # 5. 연결
    live = [c for c in changes if not c.get("merged")]
    for kind, title, join, col in (
            ("P", "36종 품목", "JOIN products x ON x.product_code = v.target", "product_id"),
            ("S", "부재료 · 물 · 조리도구 · 조리중간재", "JOIN staple_items x ON x.name = v.target", "staple_id")):
        part = [c for c in live if c["kind"] == kind]
        w(f"-- 5{'a' if kind == 'P' else 'b'}. {title}에 연결 ({len(part):,}줄). 그램은 원문 표기를 환산한 값이고,")
        w("--     환산할 수 없는 줄은 NULL 로 두어 기본 분량표가 채운다. 원래 그램이 있으면 그대로 둔다.")
        w("UPDATE recipe_ingredients ri SET")
        w(f"    {col} = x.{'product_id' if kind == 'P' else 'staple_id'},")
        w(f"    is_main = {'TRUE' if kind == 'P' else 'FALSE'},")
        w("    label = v.label,")
        w("    amount_text = CASE WHEN v.set_text THEN v.amount_text ELSE ri.amount_text END,")
        w("    amount_gram = COALESCE(ri.amount_gram, v.amount_gram)")
        w("FROM recipes r, (VALUES")
        w(",\n".join(
            f"    ({q(c['source_ref'])}, {c['sort_order']}, {q(c['old_label'])}, {q(c['label'])}, "
            f"{q(c['target'])}, {'TRUE' if c['text_changed'] else 'FALSE'}, {q(c['amount_text'])}, "
            f"{num(c['amount_gram']) if c['amount_gram'] else 'NULL::numeric'})"
            for c in part))
        w(") AS v(source_ref, sort_order, old_label, label, target, set_text, amount_text, amount_gram)")
        w(join)
        w("WHERE r.recipe_id = ri.recipe_id AND r.source_name = 'CHEF_CHOICE_BLOG' AND r.source_ref = v.source_ref")
        w(f"  AND ri.sort_order = v.sort_order AND ri.label = v.old_label AND {guard};")
        w("")

    # 6. 참깨
    w("-- 6. 참깨(sesame) → 단가표 '통깨' 로 통일. 프론트 품목 사전에서 빠져 있고(produceCatalog.ts)")
    w("--    시세 파이프라인도 수집하지 않아, 시세도 단가도 없이 모든 줄이 \"—\" 였다. 분량·표기는 그대로 둔다.")
    w("--    참깨와 통깨는 같은 재료라 한 항목으로 둔다. 단가 1kg 30,000원은 지정값(2026-09-23, V16 의 32,900 을")
    w("--    대체). 분량 미표기 줄은 통깨의 기본 분량(V18, 1숟가락 8g)을 쓴다.")
    sesame_price = int(prices["참깨"]["price_per_basis"])
    w(f"UPDATE staple_items SET price_per_basis = {sesame_price},")
    w("    aliases = CASE WHEN ',' || coalesce(aliases, '') || ',' LIKE '%,참깨,%' THEN aliases")
    w("                   ELSE coalesce(aliases || ',', '') || '참깨' END,")
    w(f"    updated_at = CURRENT_TIMESTAMP WHERE name = {q(SESAME_STAPLE)};")
    w("UPDATE recipe_ingredients ri SET product_id = NULL, is_main = FALSE,")
    w(f"    staple_id = (SELECT staple_id FROM staple_items WHERE name = {q(SESAME_STAPLE)})")
    w(f"WHERE ri.product_id = (SELECT product_id FROM products WHERE product_code = {q(SESAME_CODE)});")
    w("")

    # 7. 검산
    w("-- 7. 검산. 레시피에 쓰이는 부재료에 단가가 빠져 있으면 실패시킨다(이번 변경이 책임지는 불변식).")
    w("--    스냅숏과 다른 운영 줄 때문에 남은 미연결은 알림만 남긴다 — 관리자 '다시 매핑'으로 잡힌다.")
    w("DO $$")
    w("DECLARE n_unpriced INTEGER; n_unmapped INTEGER; n_sesame INTEGER;")
    w("BEGIN")
    owned = sorted(new_names) + fill + [INTERMEDIATE, WATER, TOOL, SESAME_STAPLE]
    w("    SELECT count(*) INTO n_unpriced FROM recipe_ingredients ri JOIN staple_items s USING (staple_id)")
    w("     WHERE s.price_per_basis IS NULL AND s.name IN (")
    for i in range(0, len(owned), 12):
        w("        " + ", ".join(q(n) for n in owned[i:i + 12]) + ("," if i + 12 < len(owned) else ""))
    w("     );")
    w("    SELECT count(*) INTO n_unmapped FROM recipe_ingredients WHERE product_id IS NULL AND staple_id IS NULL;")
    w("    SELECT count(*) INTO n_sesame FROM recipe_ingredients ri JOIN products p USING (product_id)")
    w(f"     WHERE p.product_code = {q(SESAME_CODE)};")
    w("    IF n_unpriced > 0 OR n_sesame > 0 THEN")
    w("        RAISE EXCEPTION 'V20 검산 실패: 단가 없는 부재료 줄 %, 참깨 줄 %', n_unpriced, n_sesame;")
    w("    END IF;")
    w("    RAISE NOTICE 'V20: 남은 미연결 재료 줄 %', n_unmapped;")
    w("END $$;")

    Path(args.out).write_text("\n".join(L) + "\n", encoding="utf-8")

    with open(args.report, "w", encoding="utf-8-sig", newline="") as f:
        cw = csv.writer(f)
        cw.writerow(["source_ref", "sort_order", "old_label", "label", "target", "old_amount_text",
                     "amount_text", "amount_gram", "gram_method", "merged"])
        for c in sorted(changes, key=lambda c: (int(c["source_ref"]), c["sort_order"])):
            cw.writerow([c["source_ref"], c["sort_order"], c["old_label"], c["label"],
                         f"{c['kind']}:{c['target']}", c["old_text"] or "", c["amount_text"] or "",
                         "" if c["amount_gram"] is None else c["amount_gram"], c["how"],
                         "Y" if c.get("merged") else ""])
        for d in deletes:
            cw.writerow([d["source_ref"], d["sort_order"], d["label"], "", "X:삭제", d["amount_text"],
                         "", "", "", ""])

    print(f"변경 {len(changes):,}줄 (병합 흡수 {len(absorbed):,}) · 삭제 {len(deletes):,}줄 · "
          f"신규 부재료 {len(new_names)}종")
    print("그램:", dict(how))
    print(f"-> {args.out}\n-> {args.report}")
    return 0


def groupby_ref(changes):
    out = defaultdict(list)
    for c in changes:
        out[c["source_ref"]].append(c)
    return out


if __name__ == "__main__":
    sys.exit(main())
