-- [DEPRECATED] 이 파일의 모든 DDL은 Flyway 마이그레이션(V1__init_schema.sql)으로 완전 통합되었습니다.
-- 더 이상 수동으로 실행하지 마세요. 애플리케이션 기동 시 Flyway가 자동 적용합니다.
ALTER TABLE members ADD COLUMN IF NOT EXISTS role VARCHAR(20) NOT NULL DEFAULT 'USER';
ALTER TABLE members ADD COLUMN IF NOT EXISTS push_enabled BOOLEAN NOT NULL DEFAULT true;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'ck_members_role'
          AND conrelid = 'members'::regclass
    ) THEN
        ALTER TABLE members ADD CONSTRAINT ck_members_role
            CHECK (role IN ('USER', 'ADMIN'));
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS suggestions (
    suggestion_id BIGSERIAL PRIMARY KEY,
    member_id BIGINT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    title VARCHAR(200) NOT NULL,
    content TEXT NOT NULL,
    category VARCHAR(20) NOT NULL CHECK (category IN ('PRICE', 'RECIPE', 'BUG', 'ETC')),
    status VARCHAR(20) NOT NULL DEFAULT 'BEFORE_RECEIPT'
        CHECK (status IN ('BEFORE_RECEIPT', 'RECEIVED', 'REVIEWING', 'IN_PROGRESS', 'COMPLETED', 'REJECTED')),
    is_secret BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS suggestion_comments (
    comment_id BIGSERIAL PRIMARY KEY,
    suggestion_id BIGINT NOT NULL REFERENCES suggestions(suggestion_id) ON DELETE CASCADE,
    member_id BIGINT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
    author_type VARCHAR(20) NOT NULL CHECK (author_type IN ('AUTHOR', 'ADMIN')),
    content TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_suggestions_member_created
    ON suggestions (member_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_suggestion_comments_suggestion_created
    ON suggestion_comments (suggestion_id, created_at ASC);
