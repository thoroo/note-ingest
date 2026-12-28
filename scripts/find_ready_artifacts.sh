#!/usr/bin/env bash
set -euo pipefail

BASE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PROJECTS_DIR="$BASE_DIR/projects"

find_summary_for_project() {
  local project_dir="$1"
  local note

  [[ -f "$project_dir/state/summary_done" ]] || return 0
  [[ ! -f "$project_dir/state/n8n_summary_done" ]] || return 0

  note="$(find "$project_dir/export/notes" -maxdepth 1 -type f -name '*.md' | sort | head -n 1 || true)"
  [[ -n "${note:-}" ]] || return 0

  printf '%s\tsummary\t%s\t%s\n' \
    "$project_dir" \
    "$note" \
    "$(basename "$note")"
}

find_archive_for_project() {
  local project_dir="$1"
  local archive

  [[ -f "$project_dir/state/archive_expected" ]] || return 0
  [[ -f "$project_dir/state/finalized" ]] || return 0
  [[ ! -f "$project_dir/state/n8n_archive_done" ]] || return 0

  archive="$(find "$project_dir/export" -maxdepth 1 -type f -name '*.7z' | sort | head -n 1 || true)"
  [[ -n "${archive:-}" ]] || return 0

  printf '%s\tarchive\t%s\t%s\n' \
    "$project_dir" \
    "$archive" \
    "$(basename "$archive")"
}

for bucket_dir in "$PROJECTS_DIR"/*; do
  [[ -d "$bucket_dir" ]] || continue

  for project_dir in "$bucket_dir"/*; do
    [[ -d "$project_dir" ]] || continue
    find_summary_for_project "$project_dir"
  done
done

for bucket_dir in "$PROJECTS_DIR"/*; do
  [[ -d "$bucket_dir" ]] || continue

  for project_dir in "$bucket_dir"/*; do
    [[ -d "$project_dir" ]] || continue
    find_archive_for_project "$project_dir"
  done
done

exit 0
