"""단기예보 전국 격자 수집·정제에서 공유하는 순수 상수."""

GRID_WIDTH = 149
GRID_HEIGHT = 253
EXPECTED_VALUE_COUNT = GRID_WIDTH * GRID_HEIGHT
VALID_ISSUE_HOURS = (2, 5, 8, 11, 14, 17, 20, 23)
VARIABLE_ORDER = {"TMP": 0, "PCP": 1, "TMN": 2, "TMX": 3}
MISSING_VALUES = {
    "TMP": {-50.0, -99.0},
    "TMN": {-50.0, -99.0},
    "TMX": {-50.0, -99.0},
    "PCP": {-99.0},
}
