-- =====================================================================================
-- V15. 한 레시피에 같은 재료가 두 번 나오면 한 줄로 합친다 (조미료 등 product_id 가 NULL 인 줄)
--
-- 원문은 같은 재료를 단계마다 따로 적는다 — "소금 0.2 숟가락"(고기 밑간) 과 "소금"(채소용),
-- "물 2L"(닭발 삶기) 와 "물 1.5L"(콩나물 삶기). 재료 목록·재료비 화면에서는 한 줄이 맞다.
-- 36종 품목은 V13 시드가 이미 (recipe_id, product_id) 로 합쳤고(139건), 여기서는 나머지를 같은
-- 규칙으로 합친다. 기준은 **공백을 뺀 이름이 같은 것** — '통후추' 와 '순후추' 처럼 단가표 항목은
-- 같아도 이름이 다르면 다른 재료로 남긴다.
--
--   · 대표 줄 = 먼저 나온 줄(sort_order 최소). 이름·소제목(section)은 대표 줄 것을 쓴다.
--   · 그램     = 아는 것만 더한다. 전부 모르면 NULL 그대로.
--   · 표기     = 분량이 적힌 표기만 나온 순서대로 ' + ' 로 잇는다 ("2L + 1.5L + 180ml"). 없으면 NULL.
--   · 나머지 줄은 지운다. sort_order 는 대표 줄 것이 남으므로 UNIQUE(recipe_id, sort_order) 는 그대로다.
--
-- 시드 생성기(data-infra/recipe-crawler/export_seed_sql.py build_ingredients)도 같은 규칙으로
-- 고쳤으므로 나중에 새로 시드를 뽑으면 이 마이그레이션이 한 것과 같은 결과가 나온다.
-- =====================================================================================

DO $$
DECLARE
    n_before  INTEGER;
    n_groups  INTEGER;
    n_updated INTEGER;
    n_deleted INTEGER;
    n_left    INTEGER;
BEGIN
    SELECT count(*) INTO n_before FROM recipe_ingredients;
    SELECT count(*) INTO n_groups
      FROM (SELECT 1 FROM recipe_ingredients WHERE product_id IS NULL
             GROUP BY recipe_id, regexp_replace(label, '\s', '', 'g') HAVING count(*) > 1) d;

    -- 1) 대표 줄에 합친 분량을 쓴다
    WITH k AS (
        SELECT recipe_id, sort_order, amount_text, amount_gram,
               regexp_replace(label, '\s', '', 'g') AS key
          FROM recipe_ingredients
         WHERE product_id IS NULL
    ), grp AS (
        SELECT recipe_id, key, min(sort_order) AS keep_sort
          FROM k GROUP BY recipe_id, key HAVING count(*) > 1
    ), merged AS (
        SELECT g.recipe_id, g.key, g.keep_sort,
               (SELECT sum(amount_gram) FROM k
                 WHERE k.recipe_id = g.recipe_id AND k.key = g.key) AS gram,
               (SELECT string_agg(t.amount_text, ' + ' ORDER BY t.first_sort)
                  FROM (SELECT amount_text, min(sort_order) AS first_sort FROM k
                         WHERE k.recipe_id = g.recipe_id AND k.key = g.key AND amount_text IS NOT NULL
                         GROUP BY amount_text) t) AS txt
          FROM grp g
    )
    UPDATE recipe_ingredients i
       SET amount_gram = m.gram,
           amount_text = left(m.txt, 100)
      FROM merged m
     WHERE i.recipe_id = m.recipe_id
       AND i.product_id IS NULL
       AND i.sort_order = m.keep_sort
       AND regexp_replace(i.label, '\s', '', 'g') = m.key;
    GET DIAGNOSTICS n_updated = ROW_COUNT;

    -- 2) 나머지 줄을 지운다
    DELETE FROM recipe_ingredients i
     USING (SELECT recipe_id, regexp_replace(label, '\s', '', 'g') AS key, min(sort_order) AS keep_sort
              FROM recipe_ingredients WHERE product_id IS NULL
             GROUP BY recipe_id, regexp_replace(label, '\s', '', 'g') HAVING count(*) > 1) g
     WHERE i.recipe_id = g.recipe_id
       AND i.product_id IS NULL
       AND regexp_replace(i.label, '\s', '', 'g') = g.key
       AND i.sort_order <> g.keep_sort;
    GET DIAGNOSTICS n_deleted = ROW_COUNT;

    -- 3) 검산 — 같은 이름이 한 레시피에 두 번 남아 있으면 실패
    SELECT count(*) INTO n_left
      FROM (SELECT 1 FROM recipe_ingredients WHERE product_id IS NULL
             GROUP BY recipe_id, regexp_replace(label, '\s', '', 'g') HAVING count(*) > 1) d;
    IF n_left > 0 OR n_updated <> n_groups THEN
        RAISE EXCEPTION '중복 재료 정리 실패: 그룹 % / 갱신 % / 남은 중복 %', n_groups, n_updated, n_left;
    END IF;
    RAISE NOTICE '중복 재료 정리: % 그룹 합침, % 줄 삭제 — 재료 % -> % 줄', n_groups, n_deleted, n_before, n_before - n_deleted;
END $$;
