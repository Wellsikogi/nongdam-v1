-- 자유게시판 첨부 이미지 메타데이터
CREATE TABLE IF NOT EXISTS free_board_post_images (
    image_id BIGSERIAL PRIMARY KEY,
    post_id BIGINT NOT NULL,
    url VARCHAR(500) NOT NULL,
    original_name VARCHAR(255) NOT NULL,
    size_bytes BIGINT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_free_board_post_images_post
        FOREIGN KEY (post_id) REFERENCES free_board_posts(post_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_free_board_post_images_post
    ON free_board_post_images (post_id, sort_order);
