#!/usr/bin/env python3
"""out/staple_prices_draft.csv -> Flyway 마이그레이션 V16__fix_staple_prices.sql.

하는 일은 셋이다.

  1. staple_items 125종의 price_per_basis 를 채운다. 지금은 3종(물·조리도구·멸치육수)만
     들어 있고 그마저 0원이라, 부재료에 연결된 7,897행이 재료비에 한 푼도 안 들어가고 있다.

  2. 별칭에 묶여 있던 고기 부위 7종을 독립 품목으로 뺀다. 차돌박이(42,000)와 아롱사태
     (39,100)가 `소고기` 하나로 묶여 있으면 부위마다 단가가 2배 넘게 차이 나므로 재료비가
     그만큼 틀어진다. 새 품목을 넣고, 그 이름으로 적힌 재료 행의 staple_id 를 옮기고,
     부모 품목의 aliases 에서 뺀다.

  3. 재실행해도 같은 결과가 되게 한다. INSERT 는 ON CONFLICT (name) 로, 행 이동은
     `staple_id = 부모` 조건을 걸어 이미 옮긴 행을 건드리지 않는다.

V13(seed_recipes)은 운영에 적용돼 체크섬이 고정이라 건드리지 않는다.

    python export_staple_sql.py [--out <경로>]
"""
import argparse
import csv
import io
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = Path(__file__).parent / "out" / "staple_prices_draft.csv"
DEFAULT_OUT = ROOT / "backend" / "src" / "main" / "resources" / "db" / "migration" / "V16__fix_staple_prices.sql"

# 별칭에서 떼어낼 부위. (품목명, 부모 staple_id, 부모명)
SPLITS = {
    "차돌박이": (36, "소고기"),
    "우삼겹":   (36, "소고기"),
    "아롱사태": (36, "소고기"),
    "앞다리살": (49, "돼지고기"),
    "목살":     (49, "돼지고기"),
    "뒷다리살": (49, "돼지고기"),
    "항정살":   (49, "돼지고기"),
}
# 분리 후 부모에 남길 별칭
REMAINING_ALIASES = {
    36: "쇠고기,다진소고기,소고기 다짐육,다진 소고기",
    49: "다진돼지고기,돼지고기 다짐육,다진 돼지고기",
}


def q(s):
    return "'" + s.replace("'", "''") + "'"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()

    rows = list(csv.reader(io.open(SRC, encoding="utf-8-sig")))
    existing = [r for r in rows if r and r[0].isdigit()]
    new = [r for r in rows if r and r[0] == "(신규)"]
    assert len(new) == len(SPLITS), f"신규 {len(new)}종 != SPLITS {len(SPLITS)}종"

    by_src = {}
    for r in existing:
        by_src[r[4]] = by_src.get(r[4], 0) + 1

    L = []
    L.append("-- " + "=" * 76)
    L.append("-- Flyway Migration: V16__fix_staple_prices.sql")
    L.append("-- Description: 부재료 단가 채우기 + 고기 부위 7종 별칭 분리")
    L.append("-- " + "=" * 76)
    L.append("--")
    L.append("-- staple_items 125종 가운데 단가가 들어 있던 건 3종(물·조리도구·멸치육수)이고")
    L.append("-- 그마저 전부 0원이었습니다. 그래서 부재료에 연결된 7,897행이 재료비 계산에")
    L.append("-- 한 푼도 들어가지 않았고, 화면에서 실제로 금액이 붙는 재료행은 449행(3.7%)뿐이었습니다.")
    L.append("--")
    L.append("-- 단가 출처 (원/kg 또는 원/L, " + date.today().isoformat() + " 기준):")
    for src, n in sorted(by_src.items(), key=lambda kv: -kv[1]):
        L.append(f"--   {src:<8} {n:>3}종")
    L.append("--   * 소비자원 = 한국소비자원 생필품 가격 정보(2026-08-28). 상품명의 용량으로")
    L.append("--     1kg 단가를 역산하고 업소·날짜별 중복 조사분은 중앙값을 썼습니다.")
    L.append("--   * 축평원   = 축산물품질평가원 축산유통정보 소비자가격 32일 평균.")
    L.append("--   * 지정     = 위 자료가 실제 시세와 어긋나 사람이 정한 값. 근거는 각 줄 주석에.")
    L.append("--   * 추정     = 남은 38종. 전부 소량 조미료라 재료비 기여가 3.6%입니다.")
    L.append("--")
    L.append("-- 부위 분리: 차돌박이(42,000)와 아롱사태(39,100)가 `소고기` 한 품목에 별칭으로")
    L.append("-- 묶여 있었습니다. 부위마다 단가가 2배 넘게 차이 나므로 독립 품목으로 뺍니다.")
    L.append("--")
    L.append("-- V13(seed_recipes)은 운영에 적용돼 체크섬이 고정이라 건드리지 않습니다.")
    L.append("")
    L.append("-- 1. 기존 부재료 단가")
    L.append("")
    for sid, name, unit, price, src, note, _hits, uses, _cur, _chk in existing:
        L.append(f"-- {name} · {src} · {note}")
        L.append(f"UPDATE staple_items SET price_per_basis = {price}, "
                 f"updated_at = CURRENT_TIMESTAMP WHERE staple_id = {sid};")
    L.append("")
    L.append("-- 2. 고기 부위 7종을 독립 품목으로")
    L.append("--")
    L.append("--    이름이 겹치면 단가만 갱신합니다(uk_staple_items_name).")
    L.append("")
    for _tag, name, unit, price, src, note, _parent, uses, _cur, _chk in new:
        parent_id, parent_nm = SPLITS[name]
        L.append(f"-- {name} · {src} · {note}")
        L.append("INSERT INTO staple_items (name, aliases, price_basis, price_per_basis)")
        L.append(f"VALUES ({q(name)}, NULL, 'KG', {price})")
        L.append("ON CONFLICT (name) DO UPDATE SET price_per_basis = EXCLUDED.price_per_basis,")
        L.append("                                 updated_at = CURRENT_TIMESTAMP;")
        L.append(f"-- {parent_nm}(#{parent_id})에 붙어 있던 '{name}' {uses}행을 옮긴다.")
        L.append("UPDATE recipe_ingredients SET staple_id = "
                 f"(SELECT staple_id FROM staple_items WHERE name = {q(name)})")
        L.append(f" WHERE label = {q(name)} AND staple_id = {parent_id};")
        L.append("")
    L.append("-- 3. 부모 품목의 별칭에서 분리한 이름을 뺀다")
    L.append("--")
    L.append("--    남겨 두면 관리자 화면의 '다시 매핑'이 옮긴 행을 도로 끌어옵니다.")
    L.append("")
    for pid, aliases in sorted(REMAINING_ALIASES.items()):
        L.append(f"UPDATE staple_items SET aliases = {q(aliases)}, "
                 f"updated_at = CURRENT_TIMESTAMP WHERE staple_id = {pid};")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"{out}")
    print(f"  단가 {len(existing)}종 / 신규 {len(new)}종 / 별칭 정리 {len(REMAINING_ALIASES)}건")


if __name__ == "__main__":
    main()
