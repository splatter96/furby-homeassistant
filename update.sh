#!/bin/sh
# Update a PiCompose installation of the original Furby listener.
set -eu
fail() { echo "$*" >&2; exit 1; }
[ "$(id -u)" = 0 ] || fail "Run sudo sh update.sh"
cd "$(dirname "$0")"
src=$(pwd)
cd /compose/furby || fail "No existing project at /compose/furby"
[ -f .env ] && [ -f picompose.conf ] || fail "Missing PiCompose project settings."
for f in furby_wake.py test_events.py docker-compose.yml; do
    [ -f "$f" ] && [ ! -L "$f" ] || fail "Expected existing regular file $f"
done
if cmp -s furby_wake.py "$src/furby_wake.py" && cmp -s docker-compose.yml "$src/docker-compose.yml" && cmp -s test_events.py "$src/test_events.py"; then
    echo "Update files already installed. See README.md for rebuild instructions."
    exit 0
fi
# Only replace stock files. Preserve any custom files for manual merging.
if ! sha256sum -c - <<'HASHES'
a56957162ff973fc4cfe878debdb7245a5f7bf8a297621d276c4cfbbb8b4b3c5  furby_wake.py
f748146c4cfbd4af1d1785fba13543b2e3765652fa9cddf2c664d184160c7a1f  test_events.py
593c8e4ee725b79d4e8cbe5ce2e319f9cf85b80897ed2cc53770c1fcf7823790  docker-compose.yml
HASHES
then
    fail "Files differ from the original release. Left installation untouched. See README.md."
fi
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
cp Dockerfile .dockerignore requirements.txt furby.py probe.py "$stage/"
cp "$src/furby_wake.py" "$src/test_events.py" "$src/docker-compose.yml" "$stage/"
docker compose --env-file .env -f "$stage/docker-compose.yml" config -q
docker build -t furby-wake:recovery "$stage"
backup="/var/backups/furby-$(date +%Y%m%d-%H%M%S)"
mkdir -p /var/backups
mkdir -m 700 "$backup"
cp -p furby_wake.py test_events.py docker-compose.yml "$backup/"
echo "Original files saved in $backup"
echo "Starting the updated Furby homes the mechanism. Keep gears clear."
for f in furby_wake.py test_events.py docker-compose.yml; do
    install -m 644 "$stage/$f" "$f"
done
docker image tag furby-wake:recovery furby-wake:local
docker compose up -d --no-deps --no-build --force-recreate furby
sleep 10
docker compose logs --tail 25 furby
[ -n "$(docker compose ps -q --status running furby)" ] || fail "Furby stopped. Check logs before restarting."
echo "Furby is running. Look for Ready at position and Connected in the logs."
