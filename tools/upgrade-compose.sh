#!/bin/sh
# Run from the existing installation directory with the original Compose project.
set -eu
release_dir=$(CDPATH='' cd "$(dirname "$0")/.." && pwd)
service=listening-service
target=$(cat "$release_dir/release-image.txt")
version=$(printf '%s' "$target" | sed 's/@.*//; s/.*://')
current=$(docker compose ps -q "$service")
[ -n "$current" ] || { echo "Run this command in the directory of the running Compose installation." >&2; exit 1; }
resolved=$(docker compose config --images "$service")
case "$resolved" in
    english-listening:[0-9]*|ghcr.io/wooo-li/cuckoocue:[0-9]*) ;;
    *) echo "Custom image $resolved detected. Review your image override before upgrading." >&2; exit 1 ;;
esac
# Refuse ambiguous overrides. Subsequent Compose commands must resolve the same image.
[ -z "${EL_IMAGE:-}" ] && [ -f .env ] && [ ! -L .env ] || { echo "Use the original .env and unset shell EL_IMAGE first." >&2; exit 1; }
docker pull "$target"
[ "$(docker run --rm --network none "$target" python -m listening --version)" = "$version" ]
docker exec -i "$current" python - < "$release_dir/tools/pre_upgrade.py"
umask 077
tmp=$(mktemp ./.env-upgrade.XXXXXX)
trap 'rm -f "$tmp"' EXIT
cp -p .env "$tmp"
sed '/^[[:space:]]*EL_IMAGE[[:space:]]*=/d' .env > "$tmp"
printf '\nEL_IMAGE=%s\n' "$target" >> "$tmp"
[ "$(docker compose --env-file "$tmp" config --images "$service")" = "$target" ]
previous=$(mktemp ./.env-before-upgrade.XXXXXX)
cp -p .env "$previous"
mv "$tmp" .env
echo "Previous settings: $previous"
docker compose up -d --no-build --no-deps --pull never --wait "$service"
observed=$(docker compose exec -T "$service" python -m listening --version)
[ "$observed" = "$version" ] || { echo "Unexpected running version: $observed" >&2; exit 1; }
echo "CuckooCue $observed"
