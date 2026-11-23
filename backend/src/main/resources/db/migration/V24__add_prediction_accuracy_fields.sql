-- =====================================================================================
-- V24. 예측 정확도의 근거(검증 WAPE)와 모델 학습 기간을 예측 행에 함께 남긴다
--
-- 연동 규격: catboost_price_forecaster/output.md "예측 정확도 및 학습 기준일 연동 규격".
--
-- confidence 는 V4 부터 있던 컬럼이고, 이제 AI 가 품목별 `100 - 검증 WAPE(%)` 를 넣는다.
-- 화면 표기는 "예측 정확도" 다 — 통계적 신뢰확률이 아니므로 "95.8% 확률로 맞는다" 로 쓰면 안 된다.
-- 그 수치를 설명하려면 원래 오차율과 "언제까지의 데이터로 배운 모델인가" 가 필요해서 네 컬럼을 더한다.
--
--   validation_wape_percent  학습 시 품목별 시간 순서 검증 데이터의 WAPE(%). confidence = max(0, 100 - 이 값)
--   training_data_start_date 모델이 실제 학습한 타깃 날짜의 처음
--   training_data_end_date   … 의 끝 (catboost-20260923-v1 은 2026-08-31)
--   model_updated_at         재학습 완료 시각(한국시간 오프셋 포함)
--
-- 값은 모델 버전마다 정해지고 그 모델로 낸 모든 예측 행에 같게 들어간다. 모델 버전이
-- 유니크 키(uq_product_predictions_snapshot)에 들어 있어 행과 함께 두는 편이 조회가 단순하다.
-- 재학습 전 모델로 낸 예측은 네 값이 없으므로 NULL 을 허용한다 — 화면은 "산정 중" 으로 보인다.
-- =====================================================================================

ALTER TABLE product_predictions
    ADD COLUMN validation_wape_percent  NUMERIC(6, 2),
    ADD COLUMN training_data_start_date DATE,
    ADD COLUMN training_data_end_date   DATE,
    ADD COLUMN model_updated_at         TIMESTAMP WITH TIME ZONE;

ALTER TABLE product_predictions
    ADD CONSTRAINT ck_product_predictions_wape
        CHECK (validation_wape_percent IS NULL OR validation_wape_percent >= 0),
    ADD CONSTRAINT ck_product_predictions_training_period
        CHECK (training_data_start_date IS NULL OR training_data_end_date IS NULL
               OR training_data_start_date <= training_data_end_date);

COMMENT ON COLUMN product_predictions.confidence IS '예측 정확도(%) = max(0, 100 - validation_wape_percent). 신뢰확률 아님';
COMMENT ON COLUMN product_predictions.validation_wape_percent IS '학습 시 품목별 시간 순서 검증 WAPE(%)';
COMMENT ON COLUMN product_predictions.training_data_start_date IS '모델이 학습한 타깃 날짜의 시작';
COMMENT ON COLUMN product_predictions.training_data_end_date IS '모델이 학습한 타깃 날짜의 끝';
COMMENT ON COLUMN product_predictions.model_updated_at IS '모델 재학습 완료 시각';
