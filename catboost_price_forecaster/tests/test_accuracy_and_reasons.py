from pathlib import Path
import sys
import unittest

import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parents[1]
SOURCE_DIR = PROJECT_DIR / "src"
if str(SOURCE_DIR) not in sys.path:
    sys.path.insert(0, str(SOURCE_DIR))

from agri_forecast.explanations import _period_summary
from agri_forecast.modeling import prediction_accuracy_percent
from agri_forecast.pipeline import _validate_prediction_horizons, validate_training_end_date


class AccuracyAndReasonTest(unittest.TestCase):
    def test_prediction_accuracy_is_one_minus_wape(self):
        self.assertEqual(prediction_accuracy_percent(4.2), 95.8)
        self.assertEqual(prediction_accuracy_percent(120.0), 0.0)

    def test_training_end_date_mismatch_is_rejected(self):
        validate_training_end_date("2026-08-31", "2026-08-31")
        with self.assertRaisesRegex(ValueError, "학습 타깃 종료일"):
            validate_training_end_date("2026-09-01", "2026-08-31")

    def test_stable_period_uses_small_change_message(self):
        summary = _period_summary(
            "단기적으로",
            "STABLE",
            average_price=10_050.0,
            change_percent=0.5,
            factors=[{"label": "최근 소매가격 흐름", "direction": "UP"}],
        )

        self.assertIn("예상 변동 폭이 1% 이내로 작아", summary)
        self.assertIn("뚜렷한 상승·하락 신호가 없습니다", summary)
        self.assertNotIn("최근 소매가격 흐름", summary)

    def test_nonstable_period_keeps_factor_message(self):
        summary = _period_summary(
            "중기적으로",
            "UP",
            average_price=10_500.0,
            change_percent=5.0,
            factors=[{"label": "최근 소매가격 흐름", "direction": "UP"}],
        )

        self.assertIn("최근 소매가격 흐름(상승)", summary)
        self.assertIn("상승 흐름", summary)

    def test_partial_duplicate_after_rounding_is_allowed(self):
        predictions = pd.DataFrame(
            {
                "item_code": ["POTATO"] * 7,
                "item_name": ["감자"] * 7,
                "horizon": range(1, 8),
                "predicted_retail_price_won_per_kg": [
                    1000.00,
                    1000.00,
                    1000.01,
                    1000.02,
                    1000.03,
                    1000.04,
                    1000.05,
                ],
            }
        )

        _validate_prediction_horizons(predictions)

    def test_all_horizon_prices_equal_is_rejected(self):
        predictions = pd.DataFrame(
            {
                "item_code": ["POTATO"] * 7,
                "item_name": ["감자"] * 7,
                "horizon": range(1, 8),
                "predicted_retail_price_won_per_kg": [1000.00] * 7,
            }
        )

        with self.assertRaisesRegex(ValueError, "예측가격이 모두 같은"):
            _validate_prediction_horizons(predictions)


if __name__ == "__main__":
    unittest.main()
