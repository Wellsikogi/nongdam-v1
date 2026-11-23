#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd -W)"
COMPOSE_FILE="${REPO_ROOT}/infra/compose.auction-backfill.yml"

CONTAINERS=(
  nongdam-auction-operational-backfill-a
  nongdam-auction-operational-backfill-b
  nongdam-auction-operational-backfill-c
  nongdam-auction-backfill-hdfs-publisher
)

SERVICES=(
  auction-backfill-a
  auction-backfill-b
  auction-backfill-c
  auction-backfill-hdfs-publisher
)

usage() {
  echo "사용법: bash data-infra/scripts/manage_auction_backfill.sh {resume|pause|status}"
}

show_status() {
  echo -e "NAMES\tSTATUS"
  for container in "${CONTAINERS[@]}"; do
    if docker container inspect "${container}" >/dev/null 2>&1; then
      docker ps -a \
        --filter "name=${container}" \
        --format "{{.Names}}\t{{.Status}}"
    fi
  done
  echo
  echo "진행 보고서: data-infra/data/mvp/quality/auction_backfill_publish_status.json"
}

resume_backfill() {
  for index in "${!CONTAINERS[@]}"; do
    container="${CONTAINERS[$index]}"
    service="${SERVICES[$index]}"
    if docker container inspect "${container}" >/dev/null 2>&1; then
      docker start "${container}" >/dev/null
      echo "RESUMED: ${container}"
    else
      docker compose -f "${COMPOSE_FILE}" up -d "${service}"
      echo "CREATED: ${container}"
    fi
  done
  show_status
}

pause_backfill() {
  for container in "${CONTAINERS[@]}"; do
    if ! docker container inspect "${container}" >/dev/null 2>&1; then
      continue
    fi
    if [[ "$(docker inspect -f '{{.State.Running}}' "${container}")" == "true" ]]; then
      docker stop --time 30 "${container}" >/dev/null
      echo "PAUSED: ${container}"
    else
      echo "ALREADY STOPPED: ${container}"
    fi
  done
  show_status
}

case "${1:-}" in
  resume)
    resume_backfill
    ;;
  pause)
    pause_backfill
    ;;
  status)
    show_status
    ;;
  *)
    usage
    exit 2
    ;;
esac
