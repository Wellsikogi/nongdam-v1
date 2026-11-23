-- 프론트 품목 사전(PRODUCE_CATALOG)의 36종을 서비스 공통 품목 코드로 확정한다.
-- 기존 product_prices의 FK를 보존하기 위해 품목 row는 삭제하지 않고 코드만 변경한다.

UPDATE products
SET product_code = CASE product_code
    WHEN 'cabbage_01' THEN 'cabbage'
    WHEN 'radish_01' THEN 'radish'
    WHEN 'onion_01' THEN 'onion'
    WHEN 'garlic_01' THEN 'garlic'
    WHEN 'green_onion_01' THEN 'greenonion'
    WHEN 'potato_01' THEN 'potato'
    WHEN 'sweet_potato_01' THEN 'sweetpotato'
    WHEN 'carrot_01' THEN 'carrot'
    WHEN 'cucumber_01' THEN 'cucumber'
    WHEN 'tomato_01' THEN 'tomato'
    WHEN 'apple_01' THEN 'apple'
    WHEN 'pear_01' THEN 'pear'
    WHEN 'watermelon_01' THEN 'watermelon'
    WHEN 'strawberry_01' THEN 'strawberry'
    ELSE product_code
END
WHERE product_code IN (
    'cabbage_01', 'radish_01', 'onion_01', 'garlic_01', 'green_onion_01',
    'potato_01', 'sweet_potato_01', 'carrot_01', 'cucumber_01', 'tomato_01',
    'apple_01', 'pear_01', 'watermelon_01', 'strawberry_01'
);

-- 기존 시드에만 있던 품목은 이력 보존을 위해 남기되 현재 서비스 목록에서는 숨긴다.
UPDATE products
SET is_active = FALSE
WHERE product_code IN ('grape_01', 'peach_01', 'rice_01', 'tangerine_01');

INSERT INTO products
    (product_code, name, unit, grade, is_active, created_at, updated_at)
VALUES
    ('beans', '콩', '1kg', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('sesame', '참깨', '1kg', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('redbean', '팥', '1kg', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('peanut', '땅콩', '1kg', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('mungbean', '녹두', '1kg', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('melon', '멜론', '1개', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('greencabbage', '양배추', '1통', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('chive', '쪽파', '1단', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('ginger', '생강', '1kg', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('pumpkin', '애호박', '1개', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('zucchini', '쥬키니', '1개', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('cherrytomato', '대추방울토마토', '1kg', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('yellowpepper', '파프리카', '1kg', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('redpepper', '피망', '1kg', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('broccoli', '브로콜리', '1개', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('spinach', '시금치', '1단', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('lettuce', '상추', '1포기', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('perilla', '깻잎', '1묶음', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('waterdropwort', '미나리', '1단', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('kingoystermushroom', '새송이버섯', '1팩', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('oystermushroom', '느타리버섯', '1팩', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
    ('enokimushroom', '팽이버섯', '1팩', '상품', TRUE, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
ON CONFLICT (product_code) DO UPDATE
SET name = EXCLUDED.name,
    unit = EXCLUDED.unit,
    grade = EXCLUDED.grade,
    is_active = TRUE,
    updated_at = CURRENT_TIMESTAMP;

