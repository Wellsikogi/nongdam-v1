-- 신고 접수 및 자유게시판 블라인드 처리
CREATE TABLE IF NOT EXISTS post_reports (
    report_id BIGSERIAL PRIMARY KEY,
    reporter_id BIGINT NOT NULL,
    target_type VARCHAR(20) NOT NULL
        CHECK (target_type IN ('POST', 'COMMENT')),
    target_id BIGINT NOT NULL,
    reason VARCHAR(50) NOT NULL
        CHECK (reason IN ('SPAM', 'ABUSE', 'FALSE_PRICE', 'ETC')),
    detail VARCHAR(500),
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING', 'RESOLVED_BLIND', 'DISMISSED')),
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_post_reports_reporter
        FOREIGN KEY (reporter_id) REFERENCES members(id) ON DELETE CASCADE,
    CONSTRAINT uk_post_reports_reporter_target
        UNIQUE (reporter_id, target_type, target_id)
);

CREATE INDEX IF NOT EXISTS idx_post_reports_target
    ON post_reports(target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_post_reports_status_created
    ON post_reports(status, created_at DESC);

ALTER TABLE free_board_posts
    ADD COLUMN IF NOT EXISTS is_blinded BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE free_board_comments
    ADD COLUMN IF NOT EXISTS is_blinded BOOLEAN NOT NULL DEFAULT FALSE;
