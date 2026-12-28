#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BASE_DIR="$(dirname -- "$SCRIPT_DIR")"

if [[ "${1:-}" == "--version" ]]; then
  cat "$BASE_DIR/VERSION"
  exit 0
fi

ENV_FILE="$BASE_DIR/.env"
LOG_DIR="$BASE_DIR/logs"
PROJECTS_DIR="$BASE_DIR/projects"
PYTHON="$BASE_DIR/.venv/bin/python"

PREPARE_SCRIPT="$SCRIPT_DIR/prepare_input.py"
TRANSCRIBE_SCRIPT="$SCRIPT_DIR/transcribe_source.py"
EXTRACT_SCRIPT="$SCRIPT_DIR/extract_presentation.py"
SUMMARIZE_SCRIPT="$SCRIPT_DIR/summarize_source.py"
PACKAGE_SCRIPT="$SCRIPT_DIR/package_project.py"

PREPARE_LOG="$LOG_DIR/prepare.log"
TRANSCRIBE_LOG="$LOG_DIR/transcribe.log"
EXTRACT_LOG="$LOG_DIR/extract_presentation.log"
SUMMARIZE_LOG="$LOG_DIR/summarize.log"
PACKAGE_LOG="$LOG_DIR/package.log"

timestamp() { date -Is; }

mkdir -p "$LOG_DIR" "$PROJECTS_DIR"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

log_line() {
  local log_file="$1"
  local stage="$2"
  local msg="$3"
  printf '[%s] [%s] %s\n' "$(timestamp)" "$stage" "$msg" >>"$log_file"
}

has_state() {
  local project="$1"
  local name="$2"
  [[ -f "$project/state/$name" ]]
}

has_any_file_matching() {
  local dir="$1"
  shift
  local pattern
  for pattern in "$@"; do
    [[ -n "$(find "$dir" -maxdepth 1 -type f -name "$pattern" 2>/dev/null | head -n 1)" ]] && return 0
  done
  return 1
}

stage_ready_prepare() {
  local project="$1"
  [[ -d "$project/source" ]] || return 1
  ! has_state "$project" "input_ready"
}

stage_ready_transcribe() {
  local project="$1"
  has_state "$project" "input_ready" || return 1
  ! has_state "$project" "transcription_done" || return 1
  ! has_state "$project" "transcription_skipped" || return 1
  has_any_file_matching "$project/work" "source_video.*" "source_audio.*"
}

stage_ready_extract() {
  local project="$1"
  has_state "$project" "input_ready" || return 1
  ! has_state "$project" "presentation_done" || return 1
  has_any_file_matching "$project/work/presentation" "*.pptx" "*.ppt" "*.odp" "*.pdf" "*.png" "*.jpg" "*.jpeg" "*.webp" "*.tif" "*.tiff"
}

stage_ready_summarize() {
  local project="$1"
  ! has_state "$project" "summary_done" || return 1
  has_any_file_matching "$project/transcripts" "*.txt" || has_any_file_matching "$project/work/presentation/text" "*.txt"
}

stage_ready_package() {
  local project="$1"
  has_state "$project" "summary_done" || return 1
  ! has_state "$project" "finalized"
}

find_next_project_for_stage() {
  local stage="$1"
  local bucket
  local d
  local best_ts=""
  local best_project=""

  for bucket_dir in "$PROJECTS_DIR"/*; do
    [[ -d "$bucket_dir" ]] || continue
    bucket="$(basename "$bucket_dir")"

    for d in "$bucket_dir"/*; do
      [[ -d "$d" ]] || continue

      case "$stage" in
        prepare) stage_ready_prepare "$d" || continue ;;
        transcribe) stage_ready_transcribe "$d" || continue ;;
        extract) stage_ready_extract "$d" || continue ;;
        summarize) stage_ready_summarize "$d" || continue ;;
        package) stage_ready_package "$d" || continue ;;
        *) return 1 ;;
      esac

      local ts
      ts="$(stat -c '%Y' "$d")"
      if [[ -z "$best_ts" || "$ts" -lt "$best_ts" ]]; then
        best_ts="$ts"
        best_project="$d"
      fi
    done
  done

  printf '%s' "$best_project"
}

run_stage_for_project() {
  local project="$1"
  local stage="$2"
  local script="$3"
  local log_file="$4"
  local lock_file="$project/state/${stage}.lock"

  mkdir -p "$project/state"

  (
    exec 200>"$lock_file"
    flock -n 200 || exit 0
    exec >>"$log_file" 2>&1
    log_line "$log_file" "$stage" "runner invoked project=$project"
    log_line "$log_file" "$stage" "command: $PYTHON $script $project"
    exec "$PYTHON" "$script" "$project"
  )
}

project="$(find_next_project_for_stage prepare)"
if [[ -n "${project:-}" ]]; then
  run_stage_for_project "$project" "prepare" "$PREPARE_SCRIPT" "$PREPARE_LOG"
fi

project="$(find_next_project_for_stage transcribe)"
if [[ -n "${project:-}" ]]; then
  run_stage_for_project "$project" "transcribe" "$TRANSCRIBE_SCRIPT" "$TRANSCRIBE_LOG"
fi

project="$(find_next_project_for_stage extract)"
if [[ -n "${project:-}" ]]; then
  run_stage_for_project "$project" "extract" "$EXTRACT_SCRIPT" "$EXTRACT_LOG"
fi

project="$(find_next_project_for_stage summarize)"
if [[ -n "${project:-}" ]]; then
  run_stage_for_project "$project" "summarize" "$SUMMARIZE_SCRIPT" "$SUMMARIZE_LOG"
fi

project="$(find_next_project_for_stage package)"
if [[ -n "${project:-}" ]]; then
  run_stage_for_project "$project" "package" "$PACKAGE_SCRIPT" "$PACKAGE_LOG"
fi
