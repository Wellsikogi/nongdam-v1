-- ==============================================================================
-- Flyway Migration: V9__add_notifications.sql
-- Description: 알림 보관함(notifications) + 회원별 알림 수신 설정(member_notification_settings)
-- ==============================================================================
--
-- 기획서 7장의 DDL 초안과 다른 점이 두 가지 있습니다.
--
--  1) title 대신 target 을 씁니다.
--     프론트 계약(frontend/src/types/index.ts 의 AppNotification)이
--     { target, message } 두 조각으로 나뉘어 있고, 화면에서 target 만 브랜드색
--     굵은 글씨로 강조합니다("배추 가격이 8.4% 올랐어요"의 '배추'). title 하나로
--     합치면 그 강조를 서버가 다시 쪼개야 해서 계약을 그대로 따랐습니다.
--
--  2) link_url 을 NOT NULL 로 둡니다.
--     알림은 전부 "눌러서 어딘가로 가는 것"이라 이동 경로가 없는 알림은
--     만들 이유가 없습니다. 프론트 AppNotification.to 도 필수 필드입니다.
--
-- 버전 번호: V8 까지 사용 중이므로 다음 빈 번호는 V9 입니다.

-- 1. 알림 보관함
CREATE TABLE IF NOT EXISTS notifications (
    notification_id BIGSERIAL PRIMARY KEY,
    member_id       BIGINT       NOT NULL,
    kind            VARCHAR(30)  NOT NULL,
    target          VARCHAR(200) NOT NULL,
    message         VARCHAR(300) NOT NULL,
    link_url        VARCHAR(500) NOT NULL,
    is_read         BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_notifications_member
        FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE,
    CONSTRAINT ck_notifications_kind CHECK (kind IN (
        'PRICE_UP', 'PRICE_DOWN', 'BOARD_LIKE',
        'BOARD_COMMENT', 'SUGGESTION_COMMENT', 'RECIPE_SHORT'
    ))
);

-- 목록 조회는 항상 "내 알림을 최신순으로", 뱃지는 "내 알림 중 안 읽은 것 수" 입니다.
CREATE INDEX IF NOT EXISTS idx_notifications_member_created
    ON notifications (member_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_notifications_member_unread
    ON notifications (member_id) WHERE is_read = FALSE;

-- 2. 회원별 알림 수신 설정
--
-- 행이 없으면 "켜짐"입니다. 6종을 회원가입 시점에 미리 넣지 않는 이유는,
-- 알림 종류가 나중에 추가돼도 기존 회원이 그 종류를 자동으로 켜진 상태로
-- 받게 하기 위해서입니다(MYPAGE_BE_SPEC 5-2 의 요구사항).
-- 프론트 lib/notificationSettings.ts 의 readStored() 도 같은 규칙입니다.
--
-- 복합 PK 대신 대리키 + UNIQUE 를 쓰는 것은 favorite_products 와 같은 방식입니다
-- (JPA 에서 @IdClass 없이 다룰 수 있습니다).
CREATE TABLE IF NOT EXISTS member_notification_settings (
    member_notification_setting_id BIGSERIAL PRIMARY KEY,
    member_id  BIGINT      NOT NULL,
    kind       VARCHAR(30) NOT NULL,
    enabled    BOOLEAN     NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_member_notification_settings_member
        FOREIGN KEY (member_id) REFERENCES members(id) ON DELETE CASCADE,
    CONSTRAINT uk_member_notification_settings_member_kind
        UNIQUE (member_id, kind),
    CONSTRAINT ck_member_notification_settings_kind CHECK (kind IN (
        'PRICE_UP', 'PRICE_DOWN', 'BOARD_LIKE',
        'BOARD_COMMENT', 'SUGGESTION_COMMENT', 'RECIPE_SHORT'
    ))
);
