"""단기예보 전국 격자에서 고정 분석 격자 값만 추출하는 공통 로직."""

import re

from mvp_pipeline.short_forecast_constants import (
    EXPECTED_VALUE_COUNT,
    MISSING_VALUES,
)

NUMBER_PATTERN = re.compile(rb"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")


def extract_selected_grid_values(content, selected_indices, variable):
    """전체 토큰을 float로 만들지 않고 필요한 0-based 격자만 추출한다."""
    indices = tuple(sorted(set(int(index) for index in selected_indices)))
    if not indices:
        return []
    if indices[0] < 0 or indices[-1] >= EXPECTED_VALUE_COUNT:
        raise ValueError(
            f"격자 인덱스가 범위를 벗어났습니다: {indices[0]}~{indices[-1]}"
        )
    if variable not in MISSING_VALUES:
        raise ValueError(f"지원하지 않는 단기예보 변수입니다: {variable}")

    selected = []
    selected_position = 0
    token_count = 0
    for token_count, match in enumerate(
        NUMBER_PATTERN.finditer(bytes(content)), start=1
    ):
        zero_based_index = token_count - 1
        if zero_based_index != indices[selected_position]:
            continue
        value = float(match.group())
        selected.append(None if value in MISSING_VALUES[variable] else value)
        selected_position += 1
        if selected_position == len(indices):
            # 값은 모두 찾았지만 원문 전체 토큰 수도 확인해야 하므로 계속 스캔한다.
            selected_position = len(indices) - 1
            break

    # 선택 인덱스 뒤의 나머지 토큰을 개수 검사용으로만 센다.
    if selected:
        last_end = match.end()
        token_count += sum(1 for _ in NUMBER_PATTERN.finditer(bytes(content), last_end))

    if token_count != EXPECTED_VALUE_COUNT:
        raise ValueError(
            "단기예보 전국 격자 개수가 맞지 않습니다: "
            f"expected={EXPECTED_VALUE_COUNT}, actual={token_count}"
        )
    if len(selected) != len(indices):
        raise ValueError(
            f"선택 격자를 모두 찾지 못했습니다: expected={len(indices)}, actual={len(selected)}"
        )
    if variable == "TMP" and selected and all(value == 0.0 for value in selected):
        # 과거 격자 API는 제공 범위 밖의 TMP에 오류 대신 전국 0 배열을 반환한다.
        # 대한민국 97개 고정 격자가 한 시각에 모두 정확히 0℃인 것은 물리적으로
        # 유효한 예보로 보기 어려우므로 제공되지 않은 시간으로 명시한다.
        return [None] * len(selected)
    return selected
