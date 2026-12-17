#!/usr/bin/env bash
# Exercise the production copy command and nginx config against disposable CI containers.
set -euo pipefail
cd "$(dirname "$0")/.."
repo=$PWD
work=$(mktemp -d)
cd "$work"
mkdir -p .deploy-assets build/client/_app/immutable/entry
cat >compose.yml <<'YAML'
services:
  web:
    image: nginx:alpine
    volumes:
      - ./build:/app/build:ro
  nginx:
    image: nginx:alpine
    ports:
      - "127.0.0.1::80"
    volumes:
      - ./default.conf:/etc/nginx/conf.d/default.conf:ro
      - ./.deploy-assets:/var/www/web-assets:ro
YAML
cp "$repo/nginx/conf.d/default.conf" default.conf
export COMPOSE_PROJECT_NAME="webassets${GITHUB_RUN_ID:-$$}"
trap 'docker compose down' EXIT
entry=build/client/_app/immutable/entry
printf 'old' > "$entry/app.old.js"
printf 'start' > "$entry/start.old.js"
printf 'private' > build/server.js
docker compose up -d web
python3 "$repo/scripts/publish_web_assets.py"
mv "$entry/start.old.js" "$entry/start.fresh.js"
mv "$entry/app.old.js" "$entry/app.fresh.js"
printf 'new' > "$entry/app.fresh.js"
touch -d '15 days ago' .deploy-assets/_app/immutable/entry/app.old.js
# An expired chunk that is still in the active build gets renewed.
cp "$entry/app.fresh.js" .deploy-assets/_app/immutable/entry/app.fresh.js
touch -d '15 days ago' .deploy-assets/_app/immutable/entry/app.fresh.js
python3 "$repo/scripts/publish_web_assets.py"
test ! -e .deploy-assets/_app/immutable/entry/app.old.js
test ! -e .deploy-assets/server.js
docker compose stop web
docker compose up -d nginx
docker compose exec -T nginx nginx -t
base="http://$(docker compose port nginx 80)/_app/immutable/entry"
fetch_asset() {
    curl -fsS --retry 3 --retry-connrefused -A "EnduroHub rollout check" -D headers "$base/$1"
}
test "$(fetch_asset start.old.js)" = start
test "$(fetch_asset app.fresh.js)" = new
grep -qi 'content-type: .*javascript' headers
grep -qi 'cache-control: .*immutable' headers
