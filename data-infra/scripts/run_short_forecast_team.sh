#!/usr/bin/env bash

set -euo pipefail

IMAGE_NAME="nongdam/data-infra-dev:local"
ISSUE_HOUR="8"
REQUEST_INTERVAL="0.30"

usage() {
  cat <<'EOF'
사용법:
  bash data-infra/scripts/run_short_forecast_team.sh A
  bash data-infra/scripts/run_short_forecast_team.sh A --status-only

A, B, C는 오늘·내일 수집 인원용, D는 내일 수집 인원용,
E는 데이터 담당자용, F는 오늘 하루 지원 인원용입니다.
본인에게 배정된 문자만 입력하세요.
날짜와 Python 코드는 수정하지 않습니다.
EOF
}

if [[ $# -lt 1 || $# -gt 2 ]]; then
  usage
  exit 2
fi

WORKER_ID="${1^^}"
MODE="${2:-}"
if [[ -n "${MODE}" && "${MODE}" != "--status-only" ]]; then
  usage
  exit 2
fi

case "${WORKER_ID}" in
  A)
    RANGES=("20230908:20240502")
    ;;
  B)
    RANGES=("20240503:20240731" "20240907:20250201")
    ;;
  C)
    RANGES=("20250202:20250731" "20250829:20251024")
    ;;
  D)
    RANGES=("20251025:20260127")
    ;;
  E)
    # 데이터 담당자 PC에 부분 저장된 세 발표일을 먼저 완성한 뒤 새 구간을 수집한다.
    RANGES=(
      "20230907:20230907"
      "20240906:20240906"
      "20250828:20250828"
      "20260128:20260502"
    )
    ;;
  F)
    RANGES=("20260503:20260731")
    ;;
  *)
    echo "오류: A, B, C, D, E, F 중 하나를 입력하세요."
    usage
    exit 2
    ;;
esac

SCRIPT_DIR_POSIX="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT_POSIX="$(cd -- "${SCRIPT_DIR_POSIX}/../.." && pwd)"
REPO_ROOT_WINDOWS="$(cd -- "${SCRIPT_DIR_POSIX}/../.." && pwd -W)"
DATA_INFRA_WINDOWS="${REPO_ROOT_WINDOWS}/data-infra"
QUALITY_DIR_POSIX="${REPO_ROOT_POSIX}/data-infra/data/mvp/quality"

echo "============================================================"
echo "기상청 과거 단기예보 팀 분산 수집"
echo "담당 코드: ${WORKER_ID}"
echo "발표 시각: 08시"
echo "담당 구간:"
for range in "${RANGES[@]}"; do
  echo "  - ${range/:/ ~ }"
done
echo "============================================================"

if ! docker info >/dev/null 2>&1; then
  echo "오류: Docker Desktop이 실행 중이 아닙니다."
  echo "Docker Desktop을 켠 뒤 같은 명령을 다시 실행하세요."
  exit 1
fi

if ! docker image inspect "${IMAGE_NAME}" >/dev/null 2>&1; then
  echo "최초 실행이라 Docker 이미지를 생성합니다. 잠시 기다려 주세요."
  MSYS_NO_PATHCONV=1 docker build \
    -f "${DATA_INFRA_WINDOWS}/Dockerfile.dev" \
    -t "${IMAGE_NAME}" \
    "${DATA_INFRA_WINDOWS}"
fi

mkdir -p "${QUALITY_DIR_POSIX}"

validate_range() {
  local start_date="$1"
  local end_date="$2"
  local report_path="data/mvp/quality/team_short_forecast_${WORKER_ID}_${start_date}_${end_date}_validation.json"

  echo
  echo "현재 저장분을 검증합니다: ${start_date} ~ ${end_date}"
  MSYS_NO_PATHCONV=1 docker run --rm \
    --entrypoint python \
    --mount "type=bind,source=${DATA_INFRA_WINDOWS},target=/workspace" \
    -w /workspace \
    "${IMAGE_NAME}" \
    -u -m mvp_pipeline.validate_short_forecast_bronze_history \
    --start-date "${start_date}" \
    --end-date "${end_date}" \
    --issue-hour "${ISSUE_HOUR}" \
    --report "${report_path}" \
    --allow-incomplete
}

if [[ "${MODE}" == "--status-only" ]]; then
  for range in "${RANGES[@]}"; do
    IFS=: read -r start_date end_date <<<"${range}"
    validate_range "${start_date}" "${end_date}"
  done
  exit 0
fi

if [[ -z "${KMA_API_KEY}" ]]; then
  read -r -s -p "본인의 기상청 API허브 인증키를 붙여넣고 Enter를 누르세요: " KMA_API_KEY
  echo
fi

if [[ -z "${KMA_API_KEY}" ]]; then
  echo "오류: 인증키가 비어 있습니다."
  exit 1
fi
export KMA_API_KEY
trap 'unset KMA_API_KEY' EXIT

for range in "${RANGES[@]}"; do
  IFS=: read -r start_date end_date <<<"${range}"
  run_stamp="$(date '+%Y%m%d_%H%M%S')"
  log_path="${QUALITY_DIR_POSIX}/team_short_forecast_${WORKER_ID}_${start_date}_${end_date}_${run_stamp}.log"

  echo
  echo "수집을 시작합니다: ${start_date} ~ ${end_date}"
  echo "Git Bash와 Docker Desktop을 종료하지 마세요."

  set +e
  MSYS_NO_PATHCONV=1 docker run --rm \
    --entrypoint python \
    -e KMA_API_KEY \
    --mount "type=bind,source=${DATA_INFRA_WINDOWS},target=/workspace" \
    -w /workspace \
    "${IMAGE_NAME}" \
    -u -m mvp_pipeline.collect_short_forecast_grid_history \
    --start-date "${start_date}" \
    --end-date "${end_date}" \
    --issue-hour "${ISSUE_HOUR}" \
    --request-interval "${REQUEST_INTERVAL}" \
    --repair-incomplete-artifacts \
    --confirm-large-run 2>&1 | tee "${log_path}"
  collector_exit_code=${PIPESTATUS[0]}
  set -e

  validate_range "${start_date}" "${end_date}"

  if [[ ${collector_exit_code} -ne 0 ]]; then
    if grep -q "일일 최대 호출 용량 제한" "${log_path}"; then
      echo
      echo "오늘의 API 호출 한도에 도달했습니다. 정상적인 중단입니다."
      echo "다음 날 아래의 같은 명령을 다시 실행하면 저장된 파일을 건너뛰고 재개합니다."
      echo "  bash data-infra/scripts/run_short_forecast_team.sh ${WORKER_ID}"
      exit 0
    fi

    echo
    echo "호출 한도 이외의 오류로 중단됐습니다. 아래 로그를 데이터 담당자에게 보내주세요."
    echo "  ${log_path}"
    exit "${collector_exit_code}"
  fi
done

echo
echo "============================================================"
echo "담당 ${WORKER_ID}의 모든 날짜 수집이 완료됐습니다."
echo "전달할 폴더:"
echo "  data-infra/data/mvp/bronze/weather/short_forecast_grid"
echo "  data-infra/data/mvp/quality/team_short_forecast_${WORKER_ID}_*_validation.json"
echo "인증키는 저장되거나 전달되지 않습니다."
echo "============================================================"
