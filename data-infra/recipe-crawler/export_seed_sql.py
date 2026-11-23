#!/usr/bin/env python3
"""
out/recipes.csv + out/recipe_ingredients.csv 를 Flyway 시드 마이그레이션으로 뽑는다.

  python export_seed_sql.py                        # -> backend/.../V13__seed_recipes.sql
  python export_seed_sql.py --active-limit 0       # 자격 있는 레시피를 전부 노출
  python export_seed_sql.py --version 14 --active-limit 300

왜 마이그레이션 파일인가
  이 프로젝트는 시드도 Flyway 로 넣는다(V2, V3, V5). 그래야 모든 환경에 같은 데이터가
  같은 순서로 들어가고 이력이 남는다. 한 번 적용된 버전은 고치지 않는다 — Flyway 가
  체크섬으로 변경을 잡아 기동을 거부한다. 데이터를 다시 뽑으면 --version 을 올려
  새 파일로 만든다.

멱등성
  recipes 는 (source_name, source_ref), recipe_ingredients 는 (recipe_id, product_id) 에
  ON CONFLICT DO NOTHING 을 걸어 같은 파일을 두 번 돌려도 중복이 생기지 않는다.
  마지막에 개수를 검산해서 기대치에 못 미치면 마이그레이션을 실패시킨다 —
  조용히 반만 들어간 채 성공으로 끝나는 것보다 낫다.

products 는 product_id 가 환경마다 다를 수 있으므로 product_code 로 조인한다.

노출(is_active) 정책
  프론트가 한 번에 받는 레시피가 200개다(frontend/src/api/recipes.ts RECIPE_FETCH_LIMIT).
  782개를 다 켜 두면 어떤 200개가 보일지 API 정렬에 달리게 되므로, 기본값은
  "영상이 있고 · 매칭 신뢰도 높음 · 그램 환산된 재료가 1개 이상"인 것 가운데
  환산 재료가 많은 순(같으면 최신 글 순)으로 200개만 켠다. 나머지는 꺼진 채로
  들어가 있어 UPDATE 한 줄로 켤 수 있다.
"""
import argparse
import csv
import io
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from convert_grams import convert_universal  # noqa: E402  (공통 환산 규칙 15/5/180)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).parent
OUT = ROOT / "out"
MIGRATIONS = ROOT.parent.parent / "backend" / "src" / "main" / "resources" / "db" / "migration"

SOURCE_NAME = "CHEF_CHOICE_BLOG"
RE_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
CHUNK = 200          # INSERT 한 문장에 넣는 행 수 — 파일을 읽을 수 있는 크기로 쪼갠다


def sql_str(value):
    """SQL 문자열 리터럴. 따옴표는 두 번 써서 이스케이프한다. 빈 값은 NULL."""
    if value is None:
        return "NULL"
    text = re.sub(r"[\x00-\x1f]", " ", str(value)).strip()
    if not text:
        return "NULL"
    return "'" + text.replace("'", "''") + "'"


def sql_num(value):
    if value is None or value == "":
        return "NULL"
    return repr(float(value)) if "." in str(value) else str(int(value))


def load_csv(name):
    path = OUT / name
    if not path.exists():
        raise SystemExit(f"{path} 가 없다. 먼저 parse_recipes.py / match_youtube.py / convert_grams.py 를 돌려라.")
    with io.open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def summary_of(servings_note):
    """
    분량 기준 메모를 카드용 한 줄 소개로 다듬는다.
      "1~2인분 기준 / 계량 : 밥 숟가락, 종이컵" -> "1~2인분 기준 · 계량 밥 숟가락, 종이컵"
    블로그 본문 문장은 가져오지 않는다 — 조리 설명은 저작물이고, 분량 기준은 사실 정보다.
    메모가 없는 글(약 절반)은 NULL 로 두고 검수 화면에서 채운다.
    """
    note = (servings_note or "").strip()
    if not note:
        return None
    # 파서는 괄호 줄을 전부 메모로 담는다 — "(믹서기)", "(토치 필요)" 같은 도구 메모도 섞여 있다.
    # 분량·계량 얘기가 아닌 메모는 요약으로 쓰지 않는다.
    parts = [p.strip() for p in note.split(" / ") if re.search(r"인분|기준|계량", p)]
    if not parts:
        return None
    note = " · ".join(parts).replace("계량 : ", "계량 ").replace("계량: ", "계량 ")
    return note[:300]


def review_note_of(r, video):
    """
    관리자 검수 화면에 띄울 메모. 사람이 봐야 할 이유가 있는 글에만 적고, 나머지는 None.
    관리자가 확인하면 메모를 지우는 것이 '검수 완료'다 — 그래서 상태 컬럼을 따로 두지 않는다.
    """
    if not video:
        return "영상 없음 — 유튜브 매칭 실패. 영상을 찾아 ID를 넣거나 숨김으로 둔다"
    conf = (r.get("confidence") or "").strip()
    if conf and conf != "높음":
        gap = r.get("date_gap_days") or "?"
        return f"영상 매칭 신뢰도 {conf} ({r.get('match_method') or '?'}, 글-영상 {gap}일 차) — 영상이 맞는지 확인"
    return None


def load_staples():
    """
    공산품 단가표(staples.csv). 이름과 별칭을 공백 뺀 형태로 키잡아 {키: 행} 을 만든다.
    단가(price_per_basis)는 관리자가 화면에서 넣는 값이라 대부분 비어 있고, 물처럼 공짜인 것만 0 이다.
    """
    path = ROOT / "staples.csv"
    with io.open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    by_key, names = {}, set()
    for r in rows:
        name = r["name"].strip()
        if name in names:
            raise SystemExit(f"staples.csv 에 이름이 겹친다: {name}")
        names.add(name)
        r["grams_per_piece"] = float(r["grams_per_piece"]) if (r.get("grams_per_piece") or "").strip() else None
        r["price_per_basis"] = int(r["price_per_basis"]) if (r.get("price_per_basis") or "").strip() else None
        for key in [name] + [a.strip() for a in (r.get("aliases") or "").split(",") if a.strip()]:
            key = re.sub(r"\s+", "", key)
            if key in by_key and by_key[key]["name"] != name:
                raise SystemExit(f"staples.csv 별칭 '{key}' 가 '{by_key[key]['name']}' 와 '{name}' 에 겹친다")
            by_key[key] = r
    return rows, by_key


def load_all_ingredients(staple_keys):
    """
    재료 전체(ingredients.csv, 조미료 포함)에 36종 환산 결과(recipe_ingredients.csv)를
    (post_id, seq) 로 붙인다. 환산 결과가 있는 줄은 item_id(품목 코드)와 그램을 가진다.
    36종이 아닌 줄은 단가표에서 이름·별칭이 같은 항목을 찾아 staple 을 붙이고,
    공통 규칙(15/5/180, 개당 무게)으로 그램을 낸다.
    """
    converted = {(r["post_id"], r["seq"]): r for r in load_csv("recipe_ingredients.csv")}
    by_post = defaultdict(list)
    for r in load_csv("ingredients.csv"):
        c = converted.get((r["post_id"], r["seq"]))
        label = (r["name"] or "").strip()[:100]
        amount_text = ((r.get("amount_text") or "").strip()[:100]) or None
        staple = None if c else staple_keys.get(re.sub(r"\s+", "", label))
        if c:
            gram = float(c["amount_gram"]) if c["amount_gram"] else None
        elif staple:
            gram = convert_universal(amount_text, staple["grams_per_piece"])
        else:
            gram = None
        by_post[r["post_id"]].append({
            "seq": int(r["seq"]),
            "sort_order": int(r["seq"]),
            "section": ((r.get("section") or "").strip()[:50]) or None,
            "label": label,
            "amount_text": amount_text,
            "item_id": c["item_id"] if c else None,
            "staple_name": staple["name"] if staple else None,
            "amount_gram": gram,
        })
    return by_post


def build_ingredients(rows):
    """
    한 레시피의 재료 줄을 시드 행으로 만든다.

    같은 재료가 두 번 나오면 하나로 합친다 — 원문은 단계마다 따로 적기 때문이다
    ("소금 0.2 숟가락" 밑간 + "소금" 채소용, "물 2L" 닭발 삶기 + "물 1.5L" 콩나물 삶기).
    - 가격 추적 품목(item_id 있음)은 품목이 같으면 합친다 (782개 중 139건).
      프론트가 재료를 itemId 로 키잡고, V12 가 (recipe_id, product_id) UNIQUE 라서다.
    - 조미료 등(item_id 없음)은 공백을 뺀 이름이 같으면 합친다 — V15 와 같은 규칙.
      '통후추'와 '순후추'처럼 단가표 항목은 같아도 이름이 다르면 다른 재료로 남긴다.
    라벨·소제목은 먼저 나온 것을 쓰고, 그램은 아는 것만 더하고, 표기는 나온 순서대로 ' + ' 로 잇는다.
        대파 "종이컵 1컵"(60g) + 대파 "약 1대"(80g) -> "종이컵 1컵 + 약 1대", 140g

    sort_order 는 원문 줄 번호(seq)다. 합쳐진 재료는 처음 나온 자리를 쓴다. 번호에 구멍이
    나도 상관없다 — 순서만 맞으면 되고, 레시피 안에서 유일하다는 점이 중요하다.
    """
    out, seen = [], {}
    for r in sorted(rows, key=lambda x: x["seq"]):
        key = ("item", r["item_id"]) if r["item_id"] else ("label", re.sub(r"\s+", "", r["label"]))
        m = seen.get(key)
        if m is None:
            m = {**r, "merged_from": 1,
                 "texts": [r["amount_text"]] if r["amount_text"] else [],
                 "grams": [r["amount_gram"]] if r["amount_gram"] is not None else []}
            seen[key] = m
            out.append(m)
            continue
        m["merged_from"] += 1
        if r["amount_text"] and r["amount_text"] not in m["texts"]:
            m["texts"].append(r["amount_text"])
        if r["amount_gram"] is not None:
            m["grams"].append(r["amount_gram"])
    for m in out:
        m["amount_text"] = (" + ".join(m["texts"]) if m["texts"] else None)
        if m["amount_text"]:
            m["amount_text"] = m["amount_text"][:100]
        m["amount_gram"] = round(sum(m["grams"]), 2) if m["grams"] else None
    return out


def write_notes_migration(rows, args):
    """
    V13 은 이미 적용돼 고칠 수 없으므로, 검수 메모는 별도 버전으로 붙인다:
    컬럼 추가 + 메모가 있는 글만 (source_name, source_ref) 로 찍어 UPDATE.
    """
    noted = [x for x in rows if x["review_note"]]
    lines = []
    w = lines.append
    w("-- ==============================================================================")
    w(f"-- Flyway Migration: V{args.version}__add_recipe_review_note.sql")
    w("-- Description: 레시피 검수 메모(recipes.review_note) 컬럼 + 시드 글의 검수 사유")
    w("-- ==============================================================================")
    w("--")
    w(f"-- 이 파일은 data-infra/recipe-crawler/export_seed_sql.py --notes-only 가 만들었다 ({date.today()}).")
    w("--")
    w("-- 관리자 검수 화면(/admin/recipes)이 '검수 필요'를 고르는 기준은 두 가지다:")
    w("--   review_note 가 있거나, youtube_video_id 가 없거나.")
    w("-- 시드는 사람이 봐야 할 이유가 있는 글에만 메모를 적는다 — 영상 매칭 신뢰도가 높음이 아닌 것,")
    w("-- 영상을 못 찾은 것. 관리자가 확인하고 메모를 지우면(NULL) 그게 검수 완료다. 상태 컬럼을")
    w("-- 따로 두지 않는 이유: 사유와 상태를 한 값으로 들고 가면 '왜 봐야 하는지'를 잃지 않는다.")
    w("--")
    w(f"--   메모 대상 {len(noted)}건 = 영상 없음 {sum(1 for x in noted if not x['video_id'])}건"
      f" + 매칭 신뢰도 중간·낮음 {sum(1 for x in noted if x['video_id'])}건")
    w("")
    w("ALTER TABLE recipes ADD COLUMN IF NOT EXISTS review_note VARCHAR(200);")
    w("")
    w("-- 같은 파일을 두 번 돌려도 같은 값으로 덮어쓰기라 결과가 같다.")
    w("UPDATE recipes r")
    w("   SET review_note = v.note")
    w("  FROM (VALUES")
    w(",\n".join("    (%s, %s)" % (sql_str(x["post_id"]), sql_str(x["review_note"])) for x in noted))
    w("  ) AS v(source_ref, note)")
    w(f" WHERE r.source_name = '{SOURCE_NAME}' AND r.source_ref = v.source_ref;")
    w("")
    w("DO $$")
    w("DECLARE n INTEGER;")
    w("BEGIN")
    w(f"    SELECT count(*) INTO n FROM recipes WHERE source_name = '{SOURCE_NAME}' AND review_note IS NOT NULL;")
    w(f"    IF n < {len(noted)} THEN")
    w(f"        RAISE EXCEPTION '검수 메모 검산 실패: % 건 (기대 {len(noted)})', n;")
    w("    END IF;")
    w("    RAISE NOTICE '검수 메모 확인: % 건', n;")
    w("END $$;")
    w("")
    sql = "\n".join(lines)
    if "${" in sql:
        raise SystemExit("본문에 '${' 가 있다 — Flyway 플레이스홀더와 충돌한다.")
    out_path = Path(args.out) if args.out else MIGRATIONS / f"V{args.version}__add_recipe_review_note.sql"
    out_path.write_text(sql, encoding="utf-8", newline="\n")
    print(f"-> {out_path}  ({out_path.stat().st_size // 1024} KB)")
    print(f"검수 메모 {len(noted)}건 (영상 없음 {sum(1 for x in noted if not x['video_id'])} / "
          f"신뢰도 중간·낮음 {sum(1 for x in noted if x['video_id'])})")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", type=int, default=13, help="Flyway 버전 번호")
    ap.add_argument("--active-limit", type=int, default=200,
                    help="is_active 로 켤 최대 개수. 0 이면 자격 있는 것 전부")
    ap.add_argument("--activate-all", action="store_true",
                    help="자격과 무관하게 전부 켠다 (영상 없는 글, 매칭 신뢰도 중간·낮음 포함)")
    ap.add_argument("--notes-only", action="store_true",
                    help="레시피를 다시 넣지 않고, review_note 컬럼 추가 + 기존 행의 검수 메모 UPDATE 만 뽑는다 "
                         "(V13 처럼 이미 적용된 시드 뒤에 붙일 때)")
    ap.add_argument("--out", default=None, help="출력 경로 (기본: backend 마이그레이션 폴더)")
    args = ap.parse_args()

    recipes = load_csv("recipes.csv")
    staples, staple_keys = load_staples()
    by_post = load_all_ingredients(staple_keys)

    # --- 레시피 행 만들기 -------------------------------------------------------
    rows, merged_count = [], 0
    for r in sorted(recipes, key=lambda x: int(x["post_id"])):
        video = r["video_id"].strip() if r.get("embeddable") == "Y" else ""
        if video and not RE_VIDEO_ID.match(video):
            raise SystemExit(f"글 {r['post_id']}: 영상 ID 형식이 이상하다 {video!r}")
        ings = build_ingredients(by_post.get(r["post_id"], []))
        merged_count += sum(1 for m in ings if m["merged_from"] > 1)
        n_gram = sum(1 for m in ings if m["amount_gram"] is not None)
        rows.append({
            "post_id": r["post_id"],
            "title": r["title"].strip(),
            "summary": summary_of(r.get("servings_note")),
            "video_id": video or None,
            "duration": int(r["duration_sec"]) if video and r.get("duration_sec") else None,
            "url": r["url"],
            "date": r.get("published_at") or None,
            "confidence": r.get("confidence", ""),
            "review_note": review_note_of(r, video),
            "ingredients": ings,
            "n_gram": n_gram,
            "eligible": bool(video) and r.get("confidence") == "높음" and n_gram >= 1,
            "active": False,
        })

    # --- 노출 정책 -------------------------------------------------------------
    eligible = [x for x in rows if x["eligible"]]
    # 환산 재료 많은 순, 같으면 최신 글 순
    eligible.sort(key=lambda x: (x["n_gram"], x["date"] or ""), reverse=True)
    if args.activate_all:
        picked = rows
    elif args.active_limit == 0:
        picked = eligible
    else:
        picked = eligible[: args.active_limit]
    for x in picked:
        x["active"] = True

    n_ing_total = sum(len(x["ingredients"]) for x in rows)
    n_tracked = sum(1 for x in rows for m in x["ingredients"] if m["item_id"])
    n_untracked = n_ing_total - n_tracked
    n_stapled = sum(1 for x in rows for m in x["ingredients"] if m["staple_name"])
    n_staple_gram = sum(1 for x in rows for m in x["ingredients"] if m["staple_name"] and m["amount_gram"] is not None)
    n_active = sum(1 for x in rows if x["active"])

    if args.notes_only:
        return write_notes_migration(rows, args)

    # --- SQL 생성 --------------------------------------------------------------
    lines = []
    w = lines.append
    w(f"-- ==============================================================================")
    w(f"-- Flyway Migration: V{args.version}__seed_recipes.sql")
    w(f"-- Description: 레시피 시드 — 뚝딱이형 블로그(chef-choice.tistory.com) {len(rows)}건")
    w(f"-- ==============================================================================")
    w(f"--")
    w(f"-- 이 파일은 data-infra/recipe-crawler/export_seed_sql.py 가 만들었다 ({date.today()}).")
    w(f"-- 손으로 고치지 말고, 데이터가 바뀌면 스크립트로 다음 버전을 새로 뽑는다.")
    w(f"--")
    w(f"--   레시피 {len(rows)}건 (노출 is_active=TRUE {n_active}건 / 숨김 {len(rows) - n_active}건)")
    w(f"--   재료   {n_ing_total}줄 — 시세 36종 {n_tracked}줄(같은 품목 중복 {merged_count}건은 합침) + 조미료 등 {n_untracked}줄(product_id NULL)")
    w(f"--   단가표 {len(staples)}항목 — 조미료 등 {n_untracked}줄 중 {n_stapled}줄이 항목에 붙었고, 그중 {n_staple_gram}줄은 분량 환산까지 됐다")
    w(f"--          (단가는 관리자가 /admin/staples 에서 넣는다. 넣는 순간 재료비에 고정가로 더해진다.)")
    w(f"--   영상   {sum(1 for x in rows if x['video_id'])}건 매칭 / 신뢰도 높음 {sum(1 for x in rows if x['confidence'] == '높음')}건")
    w(f"--")
    if args.activate_all:
        n_novideo = sum(1 for x in rows if not x["video_id"])
        n_lowconf = sum(1 for x in rows if x["video_id"] and x["confidence"] != "높음")
        w(f"-- 노출 정책: 전부 켠다 (--activate-all). 영상을 못 찾은 {n_novideo}건과 영상 매칭 신뢰도가")
        w(f"--           중간·낮음인 {n_lowconf}건도 포함이다. 영상이 없으면 프론트가 자리표시를 그린다.")
        w(f"--           의심스러운 것만 끄려면:")
        w(f"--           UPDATE recipes SET is_active = FALSE WHERE source_name = '{SOURCE_NAME}' AND youtube_video_id IS NULL;")
    else:
        w(f"-- 노출 정책: 영상 있음 · 매칭 신뢰도 높음 · 그램 환산 재료 1개 이상 가운데")
        w(f"--           환산 재료 많은 순(같으면 최신 글 순)으로 {'전부' if args.active_limit == 0 else str(args.active_limit) + '개'} 만 켠다.")
        w(f"--           더 켜려면:  UPDATE recipes SET is_active = TRUE WHERE source_name = '{SOURCE_NAME}' AND source_ref IN (...);")
    w(f"--")
    w(f"-- summary 는 블로그의 분량 기준 메모(사실 정보)만 옮겼다. 본문 문장은 저작물이라 가져오지 않는다.")
    w(f"-- tags 는 비워 둔다 — 원문에 태그가 없고, 붙이는 건 편집 판단이라 검수 화면에서 한다.")
    w(f"-- like_count / view_count 는 0 에서 시작한다. 우리 서비스의 반응이어야 하므로 만들어 넣지 않는다.")
    w(f"--")
    w(f"-- 멱등: 두 번 돌려도 ON CONFLICT DO NOTHING 으로 중복이 안 생기고, 끝의 검산이 개수를 확인한다.")
    w("")

    # 1. recipes
    #    review_note 는 V14 에서 생긴 컬럼이다. 이 파일은 V14 이후 버전으로 뽑는 전제라 함께 넣는다.
    w(f"-- 1. 레시피 {len(rows)}건 (검수 메모 있는 글 {sum(1 for x in rows if x['review_note'])}건)")
    for i in range(0, len(rows), CHUNK):
        chunk = rows[i:i + CHUNK]
        w("INSERT INTO recipes")
        w("    (title, summary, youtube_video_id, video_duration_sec, source_name, source_ref, source_url, source_date, is_active, review_note)")
        w("VALUES")
        vals = []
        for x in chunk:
            vals.append("    (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)" % (
                sql_str(x["title"]), sql_str(x["summary"]), sql_str(x["video_id"]),
                sql_num(x["duration"]), sql_str(SOURCE_NAME), sql_str(x["post_id"]),
                sql_str(x["url"]), sql_str(x["date"]), "TRUE" if x["active"] else "FALSE",
                sql_str(x["review_note"]),
            ))
        w(",\n".join(vals))
        w("ON CONFLICT (source_name, source_ref) DO NOTHING;")
        w("")

    # 2. staple_items
    w(f"-- 2. 공산품 단가표 {len(staples)}항목 — data-infra/recipe-crawler/staples.csv")
    w("--    단가(price_per_basis)는 비워 둔다(물처럼 공짜인 것만 0). 관리자가 화면에서 넣는다.")
    w("--    이름이 UNIQUE 라 다시 돌려도 중복이 안 생긴다. 관리자가 고친 값은 덮어쓰지 않는다(DO NOTHING).")
    w("INSERT INTO staple_items (name, aliases, price_basis, price_per_basis, grams_per_piece)")
    w("VALUES")
    w(",\n".join("    (%s, %s, %s, %s, %s)" % (
        sql_str(s["name"]), sql_str((s.get("aliases") or "").strip() or None), sql_str(s["price_basis"].strip() or "KG"),
        sql_num(s["price_per_basis"]), sql_num(s["grams_per_piece"]),
    ) for s in staples))
    w("ON CONFLICT (name) DO NOTHING;")
    w("")

    # 3. recipe_ingredients
    w(f"-- 3. 레시피 재료 {n_ing_total}줄 — 조미료까지 전부. 36종만 product_id, 단가표 항목이면 staple_id 가 붙는다.")
    w("--    product_id 는 환경마다 다를 수 있어 product_code 로, staple_id 는 이름으로 조인한다(LEFT JOIN).")
    w("--    products 에 없는 코드가 있으면 그 줄은 WHERE 에서 빠지고, 아래 검산에서 걸린다.")
    w("--    is_main = 시세 예측 품목인가. 멱등성은 (recipe_id, sort_order) 로 잡는다 — 조미료는 product_id 가")
    w("--    NULL 이라 (recipe_id, product_id) 로는 중복을 못 잡기 때문이다.")
    flat = []
    for x in rows:
        for m in x["ingredients"]:
            flat.append((x["post_id"], m))
    for i in range(0, len(flat), CHUNK):
        chunk = flat[i:i + CHUNK]
        w("INSERT INTO recipe_ingredients (recipe_id, product_id, staple_id, label, section, amount_text, amount_gram, is_main, sort_order)")
        w("SELECT r.recipe_id, p.product_id, s.staple_id, v.label, v.section, v.amount_text, v.amount_gram::numeric(8,2),")
        w("       (v.product_code IS NOT NULL), v.sort_order::integer")
        w("FROM (VALUES")
        vals = []
        for post_id, m in chunk:
            vals.append("    (%s, %s, %s, %s, %s, %s, %s, %s)" % (
                sql_str(post_id), sql_str(m["item_id"]), sql_str(m["staple_name"]), sql_str(m["label"]),
                sql_str(m["section"]), sql_str(m["amount_text"]), sql_num(m["amount_gram"]), m["sort_order"],
            ))
        w(",\n".join(vals))
        w(") AS v(source_ref, product_code, staple_name, label, section, amount_text, amount_gram, sort_order)")
        w(f"JOIN recipes  r ON r.source_name = '{SOURCE_NAME}' AND r.source_ref = v.source_ref")
        w("LEFT JOIN products p ON p.product_code = v.product_code")
        w("LEFT JOIN staple_items s ON s.name = v.staple_name")
        w("WHERE v.product_code IS NULL OR p.product_id IS NOT NULL")
        w("ON CONFLICT (recipe_id, sort_order) DO NOTHING;")
        w("")

    # 3. 검산
    w("-- 4. 검산 — 기대치에 못 미치면 마이그레이션을 실패시킨다")
    w("DO $$")
    w("DECLARE")
    w("    n_recipes INTEGER;")
    w("    n_ingredients INTEGER;")
    w("    n_tracked INTEGER;")
    w("    n_staples INTEGER;")
    w("    n_stapled INTEGER;")
    w("BEGIN")
    w("    SELECT count(*) INTO n_staples FROM staple_items;")
    w(f"    IF n_staples < {len(staples)} THEN")
    w(f"        RAISE EXCEPTION '단가표 시드 검산 실패: % 항목 (기대 {len(staples)})', n_staples;")
    w("    END IF;")
    w(f"    SELECT count(*) INTO n_recipes FROM recipes WHERE source_name = '{SOURCE_NAME}';")
    w(f"    IF n_recipes < {len(rows)} THEN")
    w(f"        RAISE EXCEPTION '레시피 시드 검산 실패: % 건 (기대 {len(rows)})', n_recipes;")
    w("    END IF;")
    w("    SELECT count(*), count(i.product_id), count(i.staple_id) INTO n_ingredients, n_tracked, n_stapled")
    w("      FROM recipe_ingredients i JOIN recipes r USING (recipe_id)")
    w(f"     WHERE r.source_name = '{SOURCE_NAME}';")
    w(f"    IF n_ingredients < {n_ing_total} OR n_tracked < {n_tracked} OR n_stapled < {n_stapled} THEN")
    w(f"        RAISE EXCEPTION '레시피 재료 시드 검산 실패: % 줄 / 시세 % 줄 / 단가표 % 줄 (기대 {n_ing_total} / {n_tracked} / {n_stapled})', n_ingredients, n_tracked, n_stapled;")
    w("    END IF;")
    w(f"    RAISE NOTICE '레시피 시드 확인: 레시피 % 건 / 재료 % 줄 (36종 % 줄, 단가표 % 줄)', n_recipes, n_ingredients, n_tracked, n_stapled;")
    w("END $$;")
    w("")

    sql = "\n".join(lines)
    # Flyway 는 ${...} 를 플레이스홀더로 치환하려 든다. 제목에 섞여 있으면 기동이 깨진다.
    if "${" in sql:
        raise SystemExit("본문에 '${' 가 있다 — Flyway 플레이스홀더와 충돌한다. 해당 제목을 확인해라.")

    out_path = Path(args.out) if args.out else MIGRATIONS / f"V{args.version}__seed_recipes.sql"
    out_path.write_text(sql, encoding="utf-8", newline="\n")

    print(f"-> {out_path}  ({out_path.stat().st_size // 1024} KB)")
    print(f"레시피 {len(rows)}건 (노출 {n_active} / 숨김 {len(rows) - n_active}) · "
          f"재료 {n_ing_total}줄 = 36종 {n_tracked}(중복 합침 {merged_count}) + 조미료 등 {n_untracked}")
    print(f"단가표 {len(staples)}항목 · 조미료 등 {n_untracked}줄 중 항목에 붙은 것 {n_stapled}줄 "
          f"({n_stapled * 100 // max(1, n_untracked)}%), 그중 분량 환산까지 된 것 {n_staple_gram}줄")
    if args.activate_all:
        print(f"전부 켰다 — 영상 없음 {sum(1 for x in rows if not x['video_id'])}건, "
              f"매칭 신뢰도 중간·낮음 {sum(1 for x in rows if x['video_id'] and x['confidence'] != '높음')}건 포함")
    else:
        print(f"노출 자격(영상·신뢰도 높음·환산재료 1+) {len(eligible)}건 중 {len(picked)}건을 켰다")
        if picked:
            print(f"켠 것 중 환산 재료 최소 {min(x['n_gram'] for x in picked)}개, 가장 오래된 글 {min(x['date'] or '' for x in picked)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
