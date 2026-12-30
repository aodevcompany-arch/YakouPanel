#!/usr/bin/env bash
set -euo pipefail

PLUGIN_DIR="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
MAIN_FILE="$PLUGIN_DIR/yakoupanel-cache.php"
README_FILE="$PLUGIN_DIR/readme.txt"

die() {
  echo "ERROR: $*" >&2
  exit 1
}

[[ -f "$MAIN_FILE" ]] || die "Missing plugin main file: $MAIN_FILE"
[[ -f "$README_FILE" ]] || die "Missing plugin readme: $README_FILE"

header_version="$(awk -F: '/^[[:space:]]*\*[[:space:]]*Version:/ {gsub(/^[[:space:]]+|[[:space:]]+$/, "", $2); print $2; exit}' "$MAIN_FILE")"
stable_tag="$(awk -F: '/^Stable tag:/ {gsub(/^[[:space:]]+|[[:space:]]+$/, "", $2); print $2; exit}' "$README_FILE")"
constant_version="$(awk -F"'" '/define\(/ && /YAKOUPANEL_CACHE_VERSION/ {print $4; exit}' "$MAIN_FILE")"

[[ -n "$header_version" ]] || die "Plugin header Version is missing."
[[ -n "$stable_tag" ]] || die "readme.txt Stable tag is missing."
[[ -n "$constant_version" ]] || die "YAKOUPANEL_CACHE_VERSION constant is missing."

[[ "$header_version" =~ ^[0-9]+(\.[0-9A-Za-z+-]+)*$ ]] || die "Invalid plugin version: $header_version"
[[ "$header_version" == "$stable_tag" ]] || die "Plugin header version ($header_version) does not match readme Stable tag ($stable_tag)."
[[ "$header_version" == "$constant_version" ]] || die "Plugin header version ($header_version) does not match YAKOUPANEL_CACHE_VERSION ($constant_version)."

echo "YakouPanel Cache version metadata OK: $header_version"
