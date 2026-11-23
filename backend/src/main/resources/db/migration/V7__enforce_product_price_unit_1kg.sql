-- 데이터 파이프라인에서 정규화된 1kg당 가격만 서비스 DB에 적재한다.
--
-- [develop 머지 시 보완]
-- 원래 이 마이그레이션은 CHECK 제약만 추가했다. 그런데 V2/V3/V5 시드가
-- product_prices 에 '1포기'·'1개'·'10개' 단위 행을 넣기 때문에, 새 DB 로
-- V1~V7 을 순서대로 돌리면 예외 없이 아래 오류로 실패했다.
--   ERROR: check constraint "ck_product_prices_unit_1kg" of relation
--          "product_prices" is violated by some row
-- 즉 이 파일은 어떤 환경에서도 성공한 적이 없다(= 이력에 기록된 적이 없으므로
-- 지금 내용을 고쳐도 checksum 충돌이 발생하지 않는다).
--
-- 해결 방식: 기존 가격을 버리지 않고 1kg 기준으로 환산한 뒤 제약을 건다.
-- 이미 적용이 끝난 V2/V3/V5 시드 파일은 건드리지 않는다(그쪽을 고치면
-- 모든 환경에서 Flyway validate 가 checksum 불일치로 깨진다).

-- ─────────────────────────────────────────────────────────────
-- 1) 단위 → 1kg 환산: price 를 kg 단가로 바꾸고 unit 을 '1kg' 로 통일
--
--    아래 중량은 KAMIS 유통 기준의 통상값이다. 실제와 다르면 이 VALUES 표의
--    숫자만 고치면 된다(계산식은 그대로 둬도 된다).
--      1포기 = 2.5kg   배추 상품 기준 한 포기 2~3kg
--      1개   = 1.2kg   무 한 개
--      10개  = 2.0kg   사과 한 개 약 200g
-- ─────────────────────────────────────────────────────────────
UPDATE product_prices pp
SET price = ROUND(pp.price / w.kg, 2),
    unit  = '1kg'
FROM (VALUES
        ('1포기', 2.500),
        ('1개',   1.200),
        ('10개',  2.000)
     ) AS w(unit_key, kg)
WHERE LOWER(REPLACE(pp.unit, ' ', '')) <> '1kg'
  AND REPLACE(pp.unit, ' ', '') = w.unit_key;

-- ─────────────────────────────────────────────────────────────
-- 2) 환산 기준이 없는 단위가 남아 있으면 조용히 넘기지 않고 멈춘다.
--    (틀린 데이터를 남기는 것보다 배포를 막고 알려주는 쪽이 안전하다)
-- ─────────────────────────────────────────────────────────────
DO $$
DECLARE
    leftover TEXT;
BEGIN
    SELECT string_agg(DISTINCT unit, ', ')
      INTO leftover
      FROM product_prices
     WHERE LOWER(REPLACE(unit, ' ', '')) <> '1kg';

    IF leftover IS NOT NULL THEN
        RAISE EXCEPTION
            '1kg 환산 기준이 없는 단위가 product_prices 에 남아 있습니다: %. '
            'V7 마이그레이션 1)번 VALUES 표에 해당 단위의 중량(kg)을 추가하세요.',
            leftover;
    END IF;
END $$;

-- ─────────────────────────────────────────────────────────────
-- 3) 이제부터는 1kg 기준 가격만 허용한다.
-- ─────────────────────────────────────────────────────────────
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'ck_product_prices_unit_1kg'
    ) THEN
        ALTER TABLE product_prices
            ADD CONSTRAINT ck_product_prices_unit_1kg
            CHECK (LOWER(REPLACE(unit, ' ', '')) = '1kg');
    END IF;
END $$;
