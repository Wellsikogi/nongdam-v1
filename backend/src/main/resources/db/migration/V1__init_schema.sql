-- ==============================================================================
-- Flyway Migration: V1__init_schema.sql
-- Description: 농담(NONGDAM) 초기 마스터 스키마 (10개 테이블 통합 정의)
-- ==============================================================================

-- 1. 회원 테이블 (members)
CREATE TABLE IF NOT EXISTS members (
    id BIGSERIAL PRIMARY KEY,
    email VARCHAR(100) NOT NULL,
    password VARCHAR(255) NOT NULL,
    nickname VARCHAR(30) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'USER',
    provider VARCHAR(20),
    provider_id VARCHAR(100),
    push_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_members_email UNIQUE (email),
    CONSTRAINT uk_members_nickname UNIQUE (nickname),
    CONSTRAINT ck_members_role CHECK (role IN ('USER', 'ADMIN'))
);

-- 2. 비밀번호 재설정 토큰 테이블 (password_reset_tokens)
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id BIGSERIAL PRIMARY KEY,
    member_id BIGINT NOT NULL,
    token VARCHAR(255) NOT NULL,
    expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    used BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT uk_password_reset_tokens_token UNIQUE (token),
    CONSTRAINT fk_password_reset_tokens_member FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE
);

-- 3. 농산물 품목 마스터 테이블 (products)
CREATE TABLE IF NOT EXISTS products (
    product_id BIGSERIAL PRIMARY KEY,
    product_code VARCHAR(50) NOT NULL,
    name VARCHAR(100) NOT NULL,
    unit VARCHAR(50) NOT NULL,
    grade VARCHAR(50),
    image_url TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_products_code UNIQUE (product_code),
    CONSTRAINT uk_products_name UNIQUE (name)
);

-- 4. 농산물 가격 스냅샷 테이블 (product_prices)
CREATE TABLE IF NOT EXISTS product_prices (
    product_price_id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL,
    market_type VARCHAR(20) NOT NULL CHECK (market_type IN ('WHOLESALE', 'RETAIL')),
    region_name VARCHAR(100) NOT NULL,
    price_date DATE NOT NULL,
    price NUMERIC(12,2) NOT NULL,
    unit VARCHAR(50) NOT NULL,
    grade VARCHAR(50),
    source_name VARCHAR(100) NOT NULL,
    collected_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_product_prices_product FOREIGN KEY (product_id) REFERENCES products(product_id) ON DELETE CASCADE,
    CONSTRAINT uq_product_prices_snapshot UNIQUE (product_id, market_type, region_name, price_date, unit, grade)
);

-- 5. 관심 농산물 테이블 (favorite_products)
CREATE TABLE IF NOT EXISTS favorite_products (
    favorite_product_id BIGSERIAL PRIMARY KEY,
    member_id BIGINT NOT NULL,
    product_id BIGINT NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_favorite_product_member_product UNIQUE (member_id, product_id),
    CONSTRAINT fk_favorite_products_member FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE,
    CONSTRAINT fk_favorite_products_product FOREIGN KEY (product_id) REFERENCES products(product_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_favorite_products_member_created ON favorite_products (member_id, created_at DESC);

-- 6. 자유게시판 게시글 테이블 (free_board_posts)
CREATE TABLE IF NOT EXISTS free_board_posts (
    post_id BIGSERIAL PRIMARY KEY,
    member_id BIGINT NOT NULL,
    title VARCHAR(200) NOT NULL,
    content TEXT NOT NULL,
    like_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_free_board_posts_member FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE
);

-- 7. 자유게시판 댓글 테이블 (free_board_comments)
CREATE TABLE IF NOT EXISTS free_board_comments (
    comment_id BIGSERIAL PRIMARY KEY,
    post_id BIGINT NOT NULL,
    member_id BIGINT NOT NULL,
    content TEXT NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_free_board_comments_post FOREIGN KEY (post_id) REFERENCES free_board_posts(post_id) ON DELETE CASCADE,
    CONSTRAINT fk_free_board_comments_member FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE
);

-- 8. 자유게시판 좋아요 테이블 (free_board_post_likes)
CREATE TABLE IF NOT EXISTS free_board_post_likes (
    like_id BIGSERIAL PRIMARY KEY,
    post_id BIGINT NOT NULL,
    member_id BIGINT NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_free_board_post_like UNIQUE (post_id, member_id),
    CONSTRAINT fk_free_board_post_likes_post FOREIGN KEY (post_id) REFERENCES free_board_posts(post_id) ON DELETE CASCADE,
    CONSTRAINT fk_free_board_post_likes_member FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE
);

-- 9. 건의게시판 게시글 테이블 (suggestions)
CREATE TABLE IF NOT EXISTS suggestions (
    suggestion_id BIGSERIAL PRIMARY KEY,
    member_id BIGINT NOT NULL,
    title VARCHAR(200) NOT NULL,
    content TEXT NOT NULL,
    category VARCHAR(20) NOT NULL CHECK (category IN ('PRICE', 'RECIPE', 'BUG', 'ETC')),
    status VARCHAR(20) NOT NULL DEFAULT 'BEFORE_RECEIPT'
        CHECK (status IN ('BEFORE_RECEIPT', 'RECEIVED', 'REVIEWING', 'IN_PROGRESS', 'COMPLETED', 'REJECTED')),
    is_secret BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_suggestions_member FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_suggestions_member_created ON suggestions (member_id, created_at DESC);

-- 10. 건의게시판 댓글(답변) 테이블 (suggestion_comments)
CREATE TABLE IF NOT EXISTS suggestion_comments (
    comment_id BIGSERIAL PRIMARY KEY,
    suggestion_id BIGINT NOT NULL,
    member_id BIGINT NOT NULL,
    author_type VARCHAR(20) NOT NULL CHECK (author_type IN ('AUTHOR', 'ADMIN')),
    content TEXT NOT NULL,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_suggestion_comments_suggestion FOREIGN KEY (suggestion_id) REFERENCES suggestions(suggestion_id) ON DELETE CASCADE,
    CONSTRAINT fk_suggestion_comments_member FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_suggestion_comments_suggestion_created ON suggestion_comments (suggestion_id, created_at ASC);
