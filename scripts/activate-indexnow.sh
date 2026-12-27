#!/usr/bin/env bash
set -euo pipefail
umask 077
source scripts/active-service.sh
main=be22f7d651bc4dd9bb725350e7bdf02a
blog=ff1ad674cf024d6f984e43d5d3686068
check_key() {
    local body
    body=$(curl -fsS -A 'EnduroHub release check' --max-time 15 "https://$1/$2.txt") && [[ "$body" == "$2" ]]
}

docker compose exec -T "$ACTIVE_API" python manage.py migrate --check
check_key www.endurohub.kr "$main" || { echo "Main key not available"; exit 1; }
echo 'Main key verified'
# Rank Math serves the blog verification file from the WordPress root.
flags=(INDEXNOW_ENABLED)
if check_key blog.endurohub.kr "$blog"; then
    echo 'Blog key verified'
    flags+=(INDEXNOW_BLOG_ENABLED)
else
    echo 'Blog key not available, continuing with races'
fi

worker=$(docker compose ps -q celery-worker)
image=$(docker inspect -f '{{.Config.Image}}' "$worker")
[[ "$image" =~ ^endurohub-api:([a-f0-9]{40})$ ]]
export WORKER_SHA="${BASH_REMATCH[1]}"
[[ -f .env && ! -L .env ]]
python3 - "${flags[@]}" <<'PY'
from pathlib import Path
import os, re, shutil, sys, tempfile

path = Path('.env')
original = data = path.read_bytes()
for flag in sys.argv[1:]:
    key = flag.encode()
    pattern = rb'(?m)^[ \t]*(?:export[ \t]+)?' + key + rb'[ \t]*=[^\n]*'
    data, count = re.subn(pattern, key + b'=true', data)
    if not count:
        data += b'\n' + key + b'=true\n'
if data != original:
    with tempfile.NamedTemporaryFile(dir='.deploy-backups', prefix='indexnow-env-', delete=False) as backup:
        backup.write(original)
    with tempfile.NamedTemporaryFile(dir='.', delete=False) as tmp:
        tmp.write(data)
    shutil.copymode(path, tmp.name)
    os.replace(tmp.name, path)
PY
docker compose up -d --no-build --no-deps --timeout 90 celery-worker
docker compose exec -T celery-worker python manage.py shell -c '
from django.conf import settings
from races.models import IndexNowSnapshot
from races.tasks import sync_indexnow, sync_blog_indexnow
from races.services.indexnow import HOST, BLOG, race_pages, blog_pages
print("worker flags", settings.INDEXNOW_ENABLED, settings.INDEXNOW_BLOG_ENABLED)
assert settings.INDEXNOW_ENABLED
for host, task, pages in [(HOST, sync_indexnow, race_pages), (BLOG, sync_blog_indexnow, blog_pages)]:
    if host == BLOG and not settings.INDEXNOW_BLOG_ENABLED:
        continue
    task()
    saved = IndexNowSnapshot.objects.get(pk=host).fingerprints
    print(host, "saved", len(saved), "current", len(pages()))
    assert saved and saved == pages()
'
docker compose ps --status running --services | grep -E '^celery-(worker|beat)$'
[[ ${#flags[@]} == 2 ]]
