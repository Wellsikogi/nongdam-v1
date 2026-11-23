#!/usr/bin/env python3
"""한국소비자원 생필품 가격 정보 → 부재료 1kg/1L 단가.

입력: 한국소비자원_생필품 가격 정보_YYYYMMDD.csv (cp949)
      컬럼 = 상품명,조사일,판매가격,판매업소,제조사,세일여부,원플러스원
      상품명 끝 괄호에 용량이 붙어 있다 — "백설 하얀설탕(1kg)", "돼지고기 삼겹살(100g)".

같은 상품이 업소·날짜별로 여러 번 조사되므로 **중앙값**을 쓴다. 평균은 세일가 한두 건에
끌려간다. 용량을 g/ml 로 환산한 뒤 1kg(1L) 단가로 올린다.

`개`·`입`·`매`처럼 무게가 아닌 단위는 환산할 수 없으므로 버린다 — 계란(15개)처럼
staple_items.grams_per_piece 가 있는 품목은 그쪽에서 따로 계산한다.
"""
import csv
import io
import re
import statistics
from collections import defaultdict

SRC = r"C:/Users/SSAFY/Downloads/한국소비자원_생필품 가격 정보_20260828.csv"

# 상품명 끝 괄호의 용량. "(1.8L)" "(300g)" "(2*180g)" "(500ml)" 등.
RE_SIZE = re.compile(
    r"\(\s*(?:(\d+(?:\.\d+)?)\s*[*xX×]\s*)?(\d+(?:\.\d+)?)\s*(kg|g|L|l|ml|mL)\s*\)\s*$"
)


def pack_grams(name):
    """상품명에서 총 용량을 g(또는 ml)으로. 환산 불가면 None."""
    m = RE_SIZE.search(name)
    if not m:
        return None
    mult = float(m.group(1)) if m.group(1) else 1.0
    qty, unit = float(m.group(2)), m.group(3).lower()
    if unit == "kg" or unit == "l":
        qty *= 1000
    return mult * qty


def load(src=SRC):
    """상품명 -> (중앙 판매가, 용량g, 원/kg, 조사건수). 용량 없는 상품은 뺀다."""
    prices = defaultdict(list)
    with io.open(src, encoding="cp949", newline="") as f:
        for row in csv.DictReader(f):
            try:
                prices[row["상품명"]].append(int(row["판매가격"]))
            except (ValueError, KeyError):
                continue

    out = {}
    for name, vals in prices.items():
        grams = pack_grams(name)
        if not grams:
            continue
        med = statistics.median(vals)
        out[name] = (med, grams, med / grams * 1000, len(vals))
    return out


def match(catalog, needles, exclude=()):
    """needles(이름+별칭) 중 하나라도 들어간 상품들의 원/kg 목록."""
    hits = []
    for name, (med, grams, per_kg, n) in catalog.items():
        if any(x in name for x in exclude):
            continue
        if any(nd in name for nd in needles):
            hits.append((name, med, grams, per_kg, n))
    return sorted(hits, key=lambda h: h[3])


if __name__ == "__main__":
    cat = load()
    print(f"용량 환산 가능한 상품 {len(cat)}종")
    for name, (med, grams, per_kg, n) in sorted(cat.items())[:10]:
        print(f"  {name:<40} {med:>8,.0f}원 / {grams:>7.0f}g = {per_kg:>9,.0f}원/kg  ({n}건)")
