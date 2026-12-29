#!/bin/sh
set -eu
cd "$(dirname "$0")"
fail() { echo "$*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || fail "Run sudo sh install.sh"
[ -d /compose ] || fail "Expected PiCompose at /compose. See README.md."
[ -c /dev/gpiochip0 ] || fail "Missing /dev/gpiochip0"
[ "$(docker info --format '{{.Architecture}}')" = aarch64 ] || [ "$(docker info --format '{{.Architecture}}')" = arm64 ] || fail "This installer expects Docker on ARM64 Raspberry Pi OS."
source_dir=$(pwd)
dest=/compose/furby
[ ! -e "$dest" ] || fail "$dest already exists. See README.md for updates."
lead=${1:-8}
case "$lead" in [1-9]|1[0-9]|20) ;; *) fail "Use a lead of 1 to 20 counts" ;; esac
url=ws://127.0.0.1:6055/
gid=$(stat -c %g /dev/gpiochip0)
export GPIO_GID="$gid" FURBY_URL="$url" FURBY_LEAD="$lead"
docker compose config -q
docker build -t furby-wake:local .
docker compose run --rm --no-deps --entrypoint python furby /app/probe.py "$url"
echo "Preflight passed. Stop any foreground Furby script before continuing."
echo "This will disable furby-wake.service if installed, then home and close the eyes."
printf 'Keep the gears clear. Type yes to install and start: '
read -r answer
[ "$answer" = yes ] || fail "Stopped before changing boot configuration."
if systemctl cat furby-wake.service >/dev/null 2>&1; then
    systemctl disable --now furby-wake.service
fi
mkdir "$dest"
install -m 644 Dockerfile requirements.txt furby.py furby_wake.py test_events.py probe.py .dockerignore docker-compose.yml README.md "$dest/"
printf 'GPIO_GID=%s\nFURBY_LEAD=%s\nFURBY_URL=%s\n' "$gid" "$lead" "$url" > "$dest/.env"
cd "$dest"
docker compose up -d --no-build
sleep 8
docker compose logs --tail=20 furby
[ -n "$(docker compose ps -q --status running furby)" ] || fail "Startup failed. Check logs before enabling boot. See README.md."
install -m 644 "$source_dir/picompose.conf" ./picompose.conf
echo "Furby running. PiCompose boot enabled."
