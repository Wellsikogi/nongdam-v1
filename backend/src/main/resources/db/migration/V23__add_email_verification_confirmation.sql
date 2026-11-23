ALTER TABLE email_verifications
    ADD COLUMN verification_token_hash VARCHAR(64),
    ADD COLUMN verification_token_expires_at TIMESTAMP WITHOUT TIME ZONE,
    ADD COLUMN verified BOOLEAN NOT NULL DEFAULT FALSE;
