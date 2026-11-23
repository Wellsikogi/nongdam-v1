-- AI가 생성한 서비스용 예측 결과만 Main PostgreSQL에 적재한다.
CREATE TABLE product_predictions (
    prediction_id BIGSERIAL PRIMARY KEY,
    product_id BIGINT NOT NULL,
    base_date DATE NOT NULL,
    target_date DATE NOT NULL,
    predicted_price NUMERIC(12, 2) NOT NULL,
    signal VARCHAR(20) NOT NULL,
    confidence NUMERIC(5, 2),
    reason TEXT,
    model_version VARCHAR(100),
    source_name VARCHAR(100),
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_product_predictions_product
        FOREIGN KEY (product_id) REFERENCES products(product_id) ON DELETE CASCADE,
    CONSTRAINT ck_product_predictions_signal
        CHECK (signal IN ('UP', 'DOWN', 'STABLE', 'CAUTION')),
    CONSTRAINT ck_product_predictions_price
        CHECK (predicted_price >= 0),
    CONSTRAINT ck_product_predictions_confidence
        CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 100),
    CONSTRAINT ck_product_predictions_dates
        CHECK (target_date >= base_date),
    CONSTRAINT uq_product_predictions_snapshot
        UNIQUE (product_id, base_date, target_date, model_version)
);

CREATE INDEX idx_product_predictions_product_target
    ON product_predictions (product_id, target_date DESC);

