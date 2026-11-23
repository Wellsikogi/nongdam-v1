-- ==============================================================================
-- Flyway Migration: V12__add_recipes.sql
-- Description: 레시피 마당 — recipes / recipe_ingredients / recipe_tags / recipe_likes
-- ==============================================================================
--
-- 기획서 7장의 DDL 초안(recipes, recipe_ingredients)과 다른 점이 다섯 가지 있습니다.
-- 전부 프론트 계약(frontend/src/data/mockRecipes.ts 의 Recipe / RecipeIngredient)을
-- 따른 결과입니다. 프론트는 아직 API 없이 그 목업을 화면 네 곳에서 직접 import 하고
-- 있어서, 그 인터페이스가 곧 응답 스펙입니다.
--
--  1) youtube_url 대신 youtube_video_id(11자)를 둡니다.
--     프론트가 ID 를 문자열에 직접 끼워 넣습니다.
--       RecipeCard.tsx      https://i.ytimg.com/vi/<youtubeId>/hqdefault.jpg
--       RecipeCostView.tsx  https://www.youtube-nocookie.com/embed/<youtubeId>
--     URL 로 내려주면 프론트가 매번 파싱해야 합니다. 영상을 못 찾은 레시피가 있어
--     (782개 중 18개) NULL 을 허용하고, 프론트는 NULL 이면 자리표시를 그립니다.
--
--  2) summary 와 tags 를 추가합니다.
--     초안은 description 하나인데, 카드는 두 줄 고정 높이의 짧은 소개(summary)를 쓰고
--     상세는 칩(tags)을 씁니다. tags 는 recipe_tags 로 뺍니다.
--
--  3) 재료 분량을 amount_text(원문)와 amount_gram(숫자) 둘로 둡니다.
--     상세 화면 "정량" 열이 "1/2통 (500g)" 같은 원문을 그대로 보여주는데, 그램에서
--     이 문자열을 역산할 수 없습니다. amount_gram 은 재료비 계산 전용입니다.
--     분량이 적혀 있지 않은 재료(전체의 18%, 대부분 참깨·대파 같은 고명)가 있어
--     NULL 을 허용합니다.
--
--  4) like_count 와 recipe_likes 를 둡니다.
--     초안에는 view_count 만 있는데 인기 레시피의 정렬 기준이 좋아요 수입니다.
--     자유게시판(free_board_posts.like_count + free_board_post_likes)과 같은 구조입니다.
--     프론트 좋아요는 지금 localStorage(RecipeLikesContext)라, 서버 저장으로 옮기는
--     첫 단계입니다.
--
--  5) (recipe_id, product_id) 를 UNIQUE 로 묶습니다.
--     프론트가 재료를 itemId 로 키잡습니다(React key, cost.priced.find). 그런데 원본
--     레시피에는 같은 품목이 두 번 오는 글이 있습니다(782개 중 139건 — "대파 종이컵 1컵"
--     과 "대파 약 1대" 가 한 글에). API 가 조회마다 합치는 대신 시드 단계에서 합쳐
--     넣고, 이 제약으로 그걸 강제합니다.
--
--  6) 재료는 조미료까지 전부 넣고, 가격을 추적하는 36종에만 product_id 를 채웁니다.
--     처음엔 36종만 넣었는데 "간장·설탕이 빠진 레시피"는 레시피가 아니었습니다.
--     product_id 가 NULL 인 재료(조미료 등)는 화면에 이름·분량만 보이고 재료비에는
--     들어가지 않습니다. UNIQUE(recipe_id, product_id) 는 NULL 끼리는 겹치지 않는
--     것으로 보므로(PostgreSQL) 조미료는 몇 줄이든 들어가고, 재실행 멱등성은
--     UNIQUE(recipe_id, sort_order) 가 맡습니다 — 한 레시피 안에서 순서는 유일합니다.
--
-- 검수 메모(review_note)는 관리자 검수 화면이 씁니다. 시드가 "영상 없음", "매칭 신뢰도
-- 중간" 처럼 사람이 봐야 할 이유를 적어 두고, 관리자가 확인하면 지웁니다(NULL).
--
-- 단위 주의 — product_prices.price 는 V7 에서 1kg 단가로 고정했고, 프론트
-- recipeCost.ts 는 price * quantityKg 로 재료비를 냅니다. amount_gram 은 그램입니다.
-- 응답 DTO 는 amountGram 을 그램 그대로 내려주고, kg 환산(/1000)은 프론트
-- api/recipes.ts 한 곳에서만 합니다 — 양쪽이 각자 나누면 재료비가 1000배로 틀어지므로
-- 나누는 자리를 하나로 고정해 둔 것입니다. 필드 이름이 단위를 말하니 서버는 옮기기만 합니다.
--
-- 버전 번호: V11 까지 사용 중이므로 다음 빈 번호는 V12 입니다.

-- 1. 레시피
--
--    source_name / source_ref 는 어디서 가져온 레시피인지입니다. 첫 시드는 뚝딱이형
--    블로그(chef-choice.tistory.com)의 글 번호가 source_ref 가 됩니다. 둘을 UNIQUE 로
--    묶어 두면 같은 시드를 다시 돌려도 중복이 생기지 않습니다. 회원이 직접 올리는
--    레시피(CRUD 는 TODO)는 source_ref 가 NULL 이고, PostgreSQL 은 UNIQUE 에서 NULL 을
--    서로 다른 값으로 보므로 여러 건이 들어갈 수 있습니다.
--
--    is_active 는 products.is_active 와 같은 뜻입니다. 영상 매칭 신뢰도가 낮거나 아직
--    검수하지 않은 레시피를 지우지 않고 목록에서만 숨기는 데 씁니다.
CREATE TABLE IF NOT EXISTS recipes (
    recipe_id          BIGSERIAL    PRIMARY KEY,
    title              VARCHAR(200) NOT NULL,
    summary            VARCHAR(300),
    youtube_video_id   VARCHAR(20),
    video_duration_sec INTEGER,
    source_name        VARCHAR(50)  NOT NULL,
    source_ref         VARCHAR(100),
    source_url         VARCHAR(500),
    -- 원 글이 올라온 날. created_at 은 시드가 들어간 시각이라 782건이 전부 같은
    -- 값이 되므로, 최신순 정렬과 검수 우선순위는 이 컬럼으로 매긴다.
    source_date        DATE,
    like_count         INTEGER      NOT NULL DEFAULT 0,
    view_count         INTEGER      NOT NULL DEFAULT 0,
    is_active          BOOLEAN      NOT NULL DEFAULT TRUE,
    -- 검수 메모. 있으면 '검수 필요'. 관리자가 확인하고 지우는 것이 검수 완료다.
    review_note        VARCHAR(200),
    created_at         TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at         TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_recipes_source
        UNIQUE (source_name, source_ref),
    -- 유튜브 영상 ID 는 11자 [A-Za-z0-9_-] 입니다. URL 을 통째로 넣는 실수를 막습니다.
    CONSTRAINT ck_recipes_youtube_video_id
        CHECK (youtube_video_id IS NULL OR youtube_video_id ~ '^[A-Za-z0-9_-]{11}$'),
    CONSTRAINT ck_recipes_video_duration_sec
        CHECK (video_duration_sec IS NULL OR video_duration_sec > 0),
    CONSTRAINT ck_recipes_like_count CHECK (like_count >= 0),
    CONSTRAINT ck_recipes_view_count CHECK (view_count >= 0)
);

-- 인기 레시피 = 노출 중인 것 가운데 좋아요 많은 순. 숨긴 레시피는 인덱스에서도 뺍니다.
CREATE INDEX IF NOT EXISTS idx_recipes_active_like_count
    ON recipes (like_count DESC) WHERE is_active = TRUE;

-- 2. 공산품 단가표 — 36종 밖의 재료(조미료·계란·두부 등)에 붙는 고정가.
--
--    시세를 예측하는 36종은 product_prices 를 따라 움직이고, 나머지는 가격이 거의
--    안 변하는 공산품이라 관리자가 1kg 또는 1L 당 단가를 손으로 넣습니다. 단가가
--    들어온 재료는 재료비에 상수로 더해집니다(price_per_basis 가 NULL 이면 아직 미입력).
--
--    분량 환산 규칙은 단순합니다 — 1숟가락 = 15g = 15ml, 1티스푼 = 5, 종이컵 = 180.
--    액체 15ml 를 15g 으로 보는 셈이라 밀도표가 필요 없고, price_basis(KG/L) 는
--    "관리자가 어느 단위로 단가를 생각했나"를 남기는 정보입니다. 계산은 둘 다
--    (그램 또는 ml) / 1000 × 단가 입니다. '1개'로 적힌 재료(계란·두부 등)만
--    grams_per_piece 가 필요합니다.
--
--    aliases 는 레시피 원문의 다른 표기를 이 항목으로 묶는 목록입니다
--    ("진간장" 에 "간장, 양조간장"). 시드가 이름·별칭이 정확히 같은 재료에 staple_id 를
--    붙이고, 나중에 별칭을 고치면 관리자 화면의 '다시 매핑'이 안 붙은 재료를 다시 봅니다.
CREATE TABLE IF NOT EXISTS staple_items (
    staple_id        BIGSERIAL    PRIMARY KEY,
    name             VARCHAR(50)  NOT NULL,
    aliases          VARCHAR(500),
    price_basis      VARCHAR(2)   NOT NULL DEFAULT 'KG',
    -- 1kg(또는 1L) 당 원. NULL 이면 미입력이라 재료비에 안 들어간다. 물처럼 공짜면 0.
    price_per_basis  INTEGER,
    grams_per_piece  NUMERIC(8,2),
    created_at       TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at       TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_staple_items_name UNIQUE (name),
    CONSTRAINT ck_staple_items_basis CHECK (price_basis IN ('KG', 'L')),
    CONSTRAINT ck_staple_items_price CHECK (price_per_basis IS NULL OR price_per_basis >= 0),
    CONSTRAINT ck_staple_items_piece CHECK (grams_per_piece IS NULL OR grams_per_piece > 0)
);

-- 3. 레시피 재료 — 원문의 재료를 조미료까지 전부 넣습니다.
--
--    product_id 는 가격을 추적하는 36종(products)일 때만 채워집니다. 그 재료만
--    아이콘·가격 링크·시세 재료비에 들어갑니다. 나머지는 staple_id 로 공산품 단가표에
--    붙으면 고정가로 계산되고, 둘 다 NULL 인 재료는 이름과 분량만 보입니다.
--    한 재료가 시세 품목이면서 공산품일 수는 없으므로 둘 중 하나만 채워집니다.
--
--    label 은 화면에 보이는 이름입니다. products.name 이 '마늘'이어도 레시피는
--    '깐마늘', '다진마늘' 처럼 손질 상태를 붙여 부르므로 따로 둡니다.
--    section 은 원문의 소제목입니다 — 닭발 글의 [닭발 삶기] [국물닭발 양념] [계란찜]
--    처럼 재료가 묶여 있으면 화면도 그 묶음으로 보여줍니다. 없으면 NULL.
--    sort_order 는 원문에 적힌 순서(줄 번호)입니다. 한 레시피 안에서 유일하고,
--    같은 시드를 다시 돌릴 때 중복을 막는 기준이기도 합니다.
--    is_main 은 시드에서 "가격 추적 품목인가"로 채웁니다(= product_id IS NOT NULL).
--    기획서 5.4.3 의 랭킹 로직이 '주재료'를 따로 셀 여지를 남겨 둔 컬럼입니다.
CREATE TABLE IF NOT EXISTS recipe_ingredients (
    recipe_ingredient_id BIGSERIAL    PRIMARY KEY,
    recipe_id            BIGINT       NOT NULL,
    product_id           BIGINT,
    staple_id            BIGINT,
    label                VARCHAR(100) NOT NULL,
    section              VARCHAR(50),
    amount_text          VARCHAR(100),
    amount_gram          NUMERIC(8,2),
    is_main              BOOLEAN      NOT NULL DEFAULT TRUE,
    sort_order           INTEGER      NOT NULL DEFAULT 0,
    CONSTRAINT fk_recipe_ingredients_recipe
        FOREIGN KEY (recipe_id) REFERENCES recipes(recipe_id) ON DELETE CASCADE,
    CONSTRAINT fk_recipe_ingredients_product
        FOREIGN KEY (product_id) REFERENCES products(product_id) ON DELETE CASCADE,
    -- 단가표 항목을 지우면 재료는 남고 고정가만 풀린다
    CONSTRAINT fk_recipe_ingredients_staple
        FOREIGN KEY (staple_id) REFERENCES staple_items(staple_id) ON DELETE SET NULL,
    CONSTRAINT ck_recipe_ingredients_one_source
        CHECK (product_id IS NULL OR staple_id IS NULL),
    -- 프론트가 재료를 품목 코드로 키잡으므로 한 레시피에 같은 품목은 한 줄이어야 합니다.
    -- NULL(조미료)끼리는 이 제약에 걸리지 않습니다.
    CONSTRAINT uk_recipe_ingredients_recipe_product
        UNIQUE (recipe_id, product_id),
    -- 한 레시피 안에서 순서는 유일합니다. 시드 재실행의 ON CONFLICT 기준이기도 합니다.
    CONSTRAINT uk_recipe_ingredients_recipe_sort
        UNIQUE (recipe_id, sort_order),
    -- 0g 은 "분량 모름"과 구분이 안 됩니다. 모르면 NULL 로 둡니다.
    CONSTRAINT ck_recipe_ingredients_amount_gram
        CHECK (amount_gram IS NULL OR amount_gram > 0)
);

-- "이 품목이 들어간 레시피" — 품목 상세의 연계 레시피 캐러셀(기획서 IA 2.3.5)과
-- 레시피 마당의 재료 검색이 이 방향으로 읽습니다.
CREATE INDEX IF NOT EXISTS idx_recipe_ingredients_product
    ON recipe_ingredients (product_id);
-- 단가표 항목별 사용 횟수(관리자 화면 정렬)와 '다시 매핑' 대상 조회
CREATE INDEX IF NOT EXISTS idx_recipe_ingredients_staple
    ON recipe_ingredients (staple_id);

-- 4. 레시피 태그
--
--    '#' 없이 저장합니다. 프론트 목업은 '#자취요리' 처럼 '#' 이 붙어 있으므로,
--    응답 DTO 에서 '#' 을 앞에 붙여 내려주면 프론트를 고치지 않아도 됩니다.
--    DB 에 '#' 이 섞여 들어가면 같은 태그가 두 개로 갈리기 때문에 CHECK 로 막습니다.
CREATE TABLE IF NOT EXISTS recipe_tags (
    recipe_tag_id BIGSERIAL   PRIMARY KEY,
    recipe_id     BIGINT      NOT NULL,
    tag           VARCHAR(30) NOT NULL,
    sort_order    INTEGER     NOT NULL DEFAULT 0,
    CONSTRAINT fk_recipe_tags_recipe
        FOREIGN KEY (recipe_id) REFERENCES recipes(recipe_id) ON DELETE CASCADE,
    CONSTRAINT uk_recipe_tags_recipe_tag
        UNIQUE (recipe_id, tag),
    CONSTRAINT ck_recipe_tags_no_hash
        CHECK (tag NOT LIKE '#%' AND length(trim(tag)) > 0)
);

-- 태그로 레시피를 거르는 방향 (#초간단 #가성비 #제철요리 필터, 기획서 IA 3.1)
CREATE INDEX IF NOT EXISTS idx_recipe_tags_tag
    ON recipe_tags (tag);

-- 5. 레시피 좋아요 — free_board_post_likes 와 같은 구조입니다.
--
--    recipes.like_count 는 자유게시판처럼 애플리케이션이 이 테이블과 함께 갱신합니다
--    (트리거를 두지 않습니다 — 기존 도메인과 방식을 맞춥니다).
--    한 회원이 한 레시피에 한 번만 누를 수 있으므로 (recipe_id, member_id) 가 UNIQUE 입니다.
CREATE TABLE IF NOT EXISTS recipe_likes (
    recipe_like_id BIGSERIAL PRIMARY KEY,
    recipe_id      BIGINT    NOT NULL,
    member_id      BIGINT    NOT NULL,
    created_at     TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_recipe_likes_recipe_member
        UNIQUE (recipe_id, member_id),
    CONSTRAINT fk_recipe_likes_recipe
        FOREIGN KEY (recipe_id) REFERENCES recipes(recipe_id) ON DELETE CASCADE,
    CONSTRAINT fk_recipe_likes_member
        FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE
);

-- 마이페이지 "좋아하는 콘텐츠 > 레시피" = 내가 누른 것을 최신순으로.
-- favorite_products 의 idx_favorite_products_member_created 와 같은 모양입니다.
CREATE INDEX IF NOT EXISTS idx_recipe_likes_member_created
    ON recipe_likes (member_id, created_at DESC);

-- 참고: notifications.kind 의 'RECIPE_SHORT' 는 V9 에서 이미 열어 두었습니다.
-- 이 테이블들이 생겼으므로 발송 조건(예: 좋아요한 레시피의 영상이 갱신될 때)을
-- 정할 수 있게 됐고, API 명세서 6.3 의 "미구현 (레시피 도메인 없음)" 은 그때 고칩니다.
