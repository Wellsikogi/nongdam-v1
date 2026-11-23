-- [DEPRECATED] 이 파일의 모든 DDL은 Flyway 마이그레이션(V1__init_schema.sql)으로 완전 통합되었습니다.
-- 더 이상 수동으로 실행하지 마세요. 애플리케이션 기동 시 Flyway가 자동 적용합니다.
CREATE TABLE IF NOT EXISTS favorite_products (
    favorite_product_id BIGSERIAL PRIMARY KEY,
    member_id BIGINT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    product_id BIGINT NOT NULL REFERENCES products(product_id) ON DELETE CASCADE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_favorite_product_member_product UNIQUE (member_id, product_id)
);

CREATE INDEX IF NOT EXISTS idx_favorite_products_member_created
    ON favorite_products (member_id, created_at DESC);
