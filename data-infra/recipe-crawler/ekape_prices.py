#!/usr/bin/env python3
"""축산물품질평가원 축산유통정보(ekapepia) 소비자가격 수집.

한국소비자원 생필품 자료에는 생육이 삼겹살·목살뿐이라 고기 단가를 못 채운다.
축평원은 축종·부위·등급별 **소매 소비자가격**을 매일 조사해 공개하므로, 소비자원과
같은 기준(소매가)으로 붙일 수 있다. 육류협회 시세는 공장출고가라 환산 계수가 필요했는데
그게 사라진다.

페이지가 표를 서버에서 렌더링하므로 HTML 의 `<th>MM월 DD일</th><td>평균</td>` 을 읽는다.
조회 기간의 일별 평균을 다시 평균 내 한 부위의 대표값으로 쓴다.

    python ekape_prices.py            # out/ekape_meat_prices.csv

부위 코드는 /supPrice/getRtsalSelectCode.json?ctsed=<축종> 의 PRDLST_CODE 다.
"""
import csv
import re
import time
import urllib.request
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).parent / "out" / "ekape_meat_prices.csv"
BASE = "https://www.ekapepia.com/v3/price/consumer/periodPrice.do"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"

# (축종코드, 축종명, 부위코드, 부위명, 등급코드, 등급명, 단위)
TARGETS = [
    ("4301", "한우",     "22", "등심",        "03", "1등급",  "원/100g"),
    ("4301", "한우",     "21", "안심",        "03", "1등급",  "원/100g"),
    ("4301", "한우",     "50", "갈비",        "03", "1등급",  "원/100g"),
    ("4301", "한우",     "40", "양지",        "03", "1등급",  "원/100g"),
    ("4301", "한우",     "36", "설도",        "03", "1등급",  "원/100g"),
    ("4304", "돼지",     "27", "삼겹살",      "",   "",       "원/100g"),
    ("4304", "돼지",     "68", "목심",        "",   "",       "원/100g"),
    ("4304", "돼지",     "28", "갈비",        "",   "",       "원/100g"),
    ("4304", "돼지",     "25", "앞다리",      "",   "",       "원/100g"),
    ("4401", "수입소",   "31", "갈비(냉동)",   "81", "미국산", "원/100g"),
    ("4401", "수입소",   "37", "갈비살(냉장)", "81", "미국산", "원/100g"),
    ("4401", "수입소",   "62", "척아이롤(냉장)", "81", "미국산", "원/100g"),
    ("4401", "수입소",   "29", "양지(냉장)",   "81", "미국산", "원/100g"),
    ("4402", "수입돼지", "27", "삼겹살",      "",   "",       "원/100g"),
    ("9901", "닭",       "99", "육계(kg)",    "00", "일반닭", "원/Kg"),
    ("9903", "계란",     "23", "XL30구",      "71", "일반란", "원/30구"),
]

# 날짜 행: <th>09월 20일 </th> 다음의 첫 <td> 가 전국 평균.
RE_ROW = re.compile(
    r"<th[^>]*>\s*(\d{2})월\s*(\d{2})일\s*</th>\s*<td[^>]*>\s*([\d,]+)\s*</td>", re.S
)


def fetch(livestock, spec, grade, start, end):
    url = (f"{BASE}?menuSn=40&boardInfoNo=&aggregationUnit=DAY"
           f"&startDate={start}&endDate={end}"
           f"&livestockType={livestock}&spec={spec}&grade={grade}")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        html = r.read().decode("utf-8", "replace")
    return [int(m.group(3).replace(",", "")) for m in RE_ROW.finditer(html)]


def to_won_per_kg(value, unit):
    """대표값을 원/kg 으로. 마리·30구처럼 무게가 아닌 단위는 환산하지 않는다."""
    if unit == "원/100g":
        return round(value * 10)
    if unit == "원/Kg":
        return round(value)
    return None


def main():
    end = date.today()
    start = end - timedelta(days=31)
    s, e = start.isoformat(), end.isoformat()

    OUT.parent.mkdir(exist_ok=True)
    rows = []
    for ls, ls_nm, spec, spec_nm, grade, grade_nm, unit in TARGETS:
        try:
            vals = fetch(ls, spec, grade, s, e)
        except Exception as exc:
            print(f"  {ls_nm} {spec_nm}: 실패 {exc}")
            continue
        if not vals:
            print(f"  {ls_nm} {spec_nm}: 데이터 없음")
            continue
        avg = sum(vals) / len(vals)
        per_kg = to_won_per_kg(avg, unit)
        rows.append([ls_nm, spec_nm, grade_nm, unit, round(avg), per_kg or "",
                     len(vals), min(vals), max(vals)])
        print(f"  {ls_nm:<6} {spec_nm:<14} {grade_nm:<6} {avg:>9,.0f} {unit}"
              + (f"  = {per_kg:>8,}원/kg" if per_kg else ""))
        time.sleep(0.5)

    with OUT.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["축종", "부위", "등급", "단위", "기간평균", "원/kg",
                    "조사일수", "최저", "최고"])
        w.writerows(rows)
    print(f"\n{OUT}  ({s} ~ {e}, {len(rows)}종)")


if __name__ == "__main__":
    main()
