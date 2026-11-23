-- 새 건의사항이 등록되었을 때 관리자에게 보내는 알림 종류를 추가한다.

ALTER TABLE notifications
    DROP CONSTRAINT IF EXISTS ck_notifications_kind;

ALTER TABLE notifications
    ADD CONSTRAINT ck_notifications_kind CHECK (kind IN (
        'PRICE_UP', 'PRICE_DOWN', 'BOARD_LIKE',
        'BOARD_COMMENT', 'SUGGESTION_COMMENT',
        'SUGGESTION_NEW', 'RECIPE_SHORT'
    ));

ALTER TABLE member_notification_settings
    DROP CONSTRAINT IF EXISTS ck_member_notification_settings_kind;

ALTER TABLE member_notification_settings
    ADD CONSTRAINT ck_member_notification_settings_kind CHECK (kind IN (
        'PRICE_UP', 'PRICE_DOWN', 'BOARD_LIKE',
        'BOARD_COMMENT', 'SUGGESTION_COMMENT',
        'SUGGESTION_NEW', 'RECIPE_SHORT'
    ));
