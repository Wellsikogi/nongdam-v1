-- ==============================================================================
-- Flyway Migration: V6__add_member_profile_and_soft_delete.sql
-- Description: 프로필 이미지, Soft Delete(탈퇴), 세션 무효화 토큰 버전 컬럼 추가 및 Partial Unique Index 구성
-- ==============================================================================

-- 1. 프로필 이미지 컬럼 추가
ALTER TABLE members ADD COLUMN IF NOT EXISTS profile_image_url VARCHAR(500);

-- 2. 회원 탈퇴(Soft Delete) 관련 컬럼 추가
ALTER TABLE members ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE members ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMP WITHOUT TIME ZONE;

-- 3. 세션/토큰 무효화용 버전 컬럼 추가 (비밀번호 변경 / 탈퇴 시 증가)
ALTER TABLE members ADD COLUMN IF NOT EXISTS token_version BIGINT NOT NULL DEFAULT 1;

-- 4. 기존 전체 UNIQUE 제약조건 삭제
--    (탈퇴 회원의 이메일/닉네임 중복 허용 및 탈퇴 닉네임 통일을 위해)
ALTER TABLE members DROP CONSTRAINT IF EXISTS uk_members_email;
ALTER TABLE members DROP CONSTRAINT IF EXISTS uk_members_nickname;

-- 5. 활성 회원(is_deleted = FALSE) 대상 부분 유니크 인덱스(Partial Unique Index) 생성
CREATE UNIQUE INDEX IF NOT EXISTS uk_members_email_active ON members (email) WHERE is_deleted = FALSE;
CREATE UNIQUE INDEX IF NOT EXISTS uk_members_nickname_active ON members (nickname) WHERE is_deleted = FALSE;
