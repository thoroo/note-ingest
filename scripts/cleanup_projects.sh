#!/usr/bin/env bash
set -euo pipefail

BASE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PROJECTS_DIR="$BASE_DIR/projects"
LOG_DIR="$BASE_DIR/logs"
CLEANUP_LOG="$LOG_DIR/cleanup.log"

RETENTION_HOURS=24

timestamp() { date -Is; }

mkdir -p "$LOG_DIR"

log() {
  printf '[%s] [cleanup] %s\n' "$(timestamp)" "$1" >>"$CLEANUP_LOG"
}

project_ready_for_cleanup() {
  local project="$1"

  [[ -f "$project/state/n8n_summary_done" ]] || return 1

  if [[ -f "$project/state/archive_expected" ]]; then
    [[ -f "$project/state/n8n_archive_done" ]] || return 1
  fi

  return 0
}

for bucket_dir in "$PROJECTS_DIR"/*; do
  [[ -d "$bucket_dir" ]] || continue

  find "$bucket_dir" -mindepth 1 -maxdepth 1 -type d | while IFS= read -r project; do
    [[ -d "$project" ]] || continue

    if [[ -f "$project/state/cleanup_locked" ]]; then
      log "Skipping locked project: $project"
      continue
    fi

    if ! project_ready_for_cleanup "$project"; then
      continue
    fi

    state_file="$project/state/n8n_summary_done"
    if [[ -f "$project/state/n8n_archive_done" ]]; then
      state_file="$project/state/n8n_archive_done"
    fi

    if [[ ! -f "$state_file" ]]; then
      continue
    fi

    mtime="$(stat -c '%Y' "$state_file")"
    now="$(date +%s)"
    age_seconds=$(( now - mtime ))
    age_hours=$(( age_seconds / 3600 ))

    if (( age_hours < RETENTION_HOURS )); then
      continue
    fi

    log "Cleaning up: $project"
    rm -rf --one-file-system "$project"
  done
done
