#!/usr/bin/env bash
set -euo pipefail

SERVICE_USER=noteingest
BASE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"

if (( EUID != 0 )); then
  echo "Run this script with sudo to manage the service account and its crontab." >&2
  exit 1
fi

if ! command -v crontab >/dev/null; then
  echo "Install the Linux host dependencies before configuring the service." >&2
  exit 1
fi

# Cron treats percent signs as line breaks and backslashes as escapes.
if [[ "$BASE_DIR" == *%* || "$BASE_DIR" == *\\* || "$BASE_DIR" == *$'\n'* || "$BASE_DIR" == *$'\r'* ]]; then
  echo "The installation path cannot contain percent signs, backslashes, or line breaks." >&2
  exit 1
fi

exec 9>/run/note-ingest-setup.lock
flock 9
cd -- "$BASE_DIR"

if ! getent passwd "$SERVICE_USER" >/dev/null; then
  useradd --system --user-group --create-home --home-dir /var/lib/noteingest \
    --shell /usr/sbin/nologin "$SERVICE_USER"
fi
service_group="$(id -gn "$SERVICE_USER")"

as_service() {
  runuser -u "$SERVICE_USER" -- "$@"
}

for relative_path in scripts/run_pipeline.sh scripts/cleanup_projects.sh requirements.txt; do
  if ! as_service test -r "$BASE_DIR/$relative_path"; then
    printf '%s cannot read %s\n' "$SERVICE_USER" "$BASE_DIR/$relative_path" >&2
    exit 1
  fi
done

for dir in logs projects .venv; do
  path="$BASE_DIR/$dir"
  if [[ ! -e "$path" && ! -L "$path" ]]; then
    install -d -o "$SERVICE_USER" -g "$service_group" -m 0750 -- "$path"
  fi
  if ! as_service test -d "$path" || ! as_service test -x "$path"; then
    printf '%s cannot access directory %s\n' "$SERVICE_USER" "$path" >&2
    exit 1
  fi
done

for dir in logs projects; do
  if ! as_service test -w "$BASE_DIR/$dir"; then
    printf '%s cannot write to %s\n' "$SERVICE_USER" "$BASE_DIR/$dir" >&2
    exit 1
  fi
done

env_file="$BASE_DIR/.env"
if [[ ! -e "$env_file" && ! -L "$env_file" ]]; then
  install -o "$SERVICE_USER" -g "$service_group" -m 0600 -- "$BASE_DIR/.env.example" "$env_file"
fi
if ! as_service test -f "$env_file" || ! as_service test -r "$env_file"; then
  printf '%s cannot read %s\n' "$SERVICE_USER" "$env_file" >&2
  exit 1
fi

python="$BASE_DIR/.venv/bin/python"
if ! as_service test -x "$python"; then
  as_service python3 -m venv "$BASE_DIR/.venv"
fi
as_service "$python" -m pip --disable-pip-version-check install -r "$BASE_DIR/requirements.txt"

cron_dir="$(mktemp -d)"
trap 'rm -rf -- "$cron_dir"' EXIT
current_crontab="$cron_dir/current"
if ! LC_ALL=C crontab -u "$SERVICE_USER" -l >"$current_crontab" 2>"$cron_dir/error"; then
  if ! grep -Fxq -- "no crontab for $SERVICE_USER" "$cron_dir/error"; then
    cat "$cron_dir/error" >&2
    exit 1
  fi
  : >"$current_crontab"
fi
updated_crontab="$cron_dir/updated"
cp -- "$current_crontab" "$updated_crontab"

add_job() {
  local schedule="$1"
  local script="$BASE_DIR/scripts/$2"
  local quoted_script="'${script//\'/\'\\\'\'}'"

  if CRON_SCRIPT="$script" CRON_QUOTED_SCRIPT="$quoted_script" awk '
      /^[[:space:]]*(#|$)/ || /^[[:space:]]*[[:alnum:]_]+[[:space:]]*=/ { next }
      index($0, ENVIRON["CRON_SCRIPT"]) || index($0, ENVIRON["CRON_QUOTED_SCRIPT"]) { found = 1 }
      END { exit !found }
    ' "$current_crontab"; then
    return
  fi
  printf '%s /bin/bash %s\n' "$schedule" "$quoted_script" >>"$updated_crontab"
}

add_job '*/5 * * * *' run_pipeline.sh
add_job '0 3 * * *' cleanup_projects.sh

if ! cmp -s -- "$current_crontab" "$updated_crontab"; then
  crontab -u "$SERVICE_USER" "$updated_crontab"
fi
printf 'Note Ingest crontab for %s\n' "$SERVICE_USER"
crontab -u "$SERVICE_USER" -l
