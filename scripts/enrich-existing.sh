#!/usr/bin/env bash
# Run only from a verified deployment. No fee/image proposal is approved here.
set -euo pipefail
umask 077
export COMPOSE_REMOVE_ORPHANS=0
revision=${1:?release}
scope=${2:?scope}
[[ "$revision" =~ ^[0-9a-f]{40}$ && "$scope" =~ ^(sample|remaining)$ ]]
test "$(git rev-parse HEAD)" = "$revision"
test "$(cat .deploy-backups/last-successful-commit)" = "$revision"
docker compose exec -T api python manage.py migrate --check
marker=".deploy-backups/enrichment-${revision}"
if [ "$scope" = sample ]; then
    bash scripts/deploy-db-backup.sh "$PWD/.deploy-backups" "$revision"
else
    test -f "$marker-sample"
fi
if [ -f "$marker-$scope" ]; then
    echo "REPORT already completed $scope"
    exit 0
fi
retry=""
if [[ "$scope" == sample && "$(git log -1 --format=%s)" == *"[recheck-enrichment-sample]"* ]]; then
    # One remaining timeout from run 51567172322. Do not re-bill other official sites.
    retry="811"
fi
start=$(date -u +%FT%TZ)
docker compose exec -T -e SCOPE="$scope" -e RETRY="$retry" crawler-worker python -u - <<'PY'
import logging, os, time
from collections import Counter
from crawler import config, enrich

config.require_llm_key()
if os.environ['RETRY']:
    # Only this foreground process. Keep the regular worker and page cap unchanged.
    enrich.NAVIGATION_SECONDS = 360
logging.basicConfig(level=logging.WARNING)
sample = {597, 714, 725, 764}
targets = enrich.fetch_targets(1000)
if len(targets) >= 1000:
    raise SystemExit("Target list may be incomplete")
probe = os.environ['SCOPE'] == 'sample'
selected = [] if os.environ['RETRY'] else [r for r in targets if (r['id'] in sample) == probe]
for item in os.environ['RETRY'].split():
    race = next((r for r in targets if r['id'] == int(item)), None)
    if race:
        selected.append(race)
    else:
        print("REPORT no longer eligible", item)
print("REPORT eligible", len(targets), "selected", len(selected), "sample", probe)
summary = Counter()
size = 1 if os.environ['RETRY'] else 8
for start in range(0, len(selected), size):
    batch = selected[start:start + size]
    print('REPORT batch', [r['id'] for r in batch], int(time.time()))
    summary.update(enrich.run_targets(batch, dry_run=False))
    print('REPORT processed', dict(summary))
PY
docker compose exec -T -e SINCE="$start" -e RETRY="$retry" api python -u - <<'PY'
import django, os, json
from collections import Counter
from datetime import datetime
django.setup()
from races.models import Race, RacePendingChange
from races.services.enrichment import confirmed_fields
since = datetime.fromisoformat(os.environ['SINCE'].replace('Z', '+00:00'))
proposals = RacePendingChange.objects.filter(status='pending', created_at__gte=since, source__in=['organizer','crawler'])
print("REPORT queued", dict(Counter(proposals.values_list('field_name', flat=True))))
for r in Race.objects.filter(pk__in=os.environ['RETRY'].split()):
    print("REPORT retry", r.pk, "outcomes", (r.collection_report or {}).get('fields'), "updated", r.updated_at >= since)
for r in Race.objects.filter(pk__in=[597, 714, 725, 764]):
    rows = r.pending_changes.filter(status="pending", field_name__in=['distances','course_images','course_image_uploads'])
    print("REPORT sample", r.pk, "courses", r.distances, "gifts", r.giveaways,
          "maps", len(r.course_image_srcs), "gift_photos", len(r.giveaway_image_srcs),
          "confirmed", bool(confirmed_fields(r)), "audit", bool(r.course_audit_token),
          "locked", r.locked_fields, "auto", r.auto_update_enabled,
          "review", [(v.pk, v.source, v.field_name, v.new_value[:600] if v.field_name=='distances' and v.new_value else '') for v in rows])
PY
curl -fsS --max-time 15 -A 'Mozilla/5.0 (deploy-healthcheck)' http://localhost/api/v1/races/ > /dev/null
curl -fsS --max-time 15 -A 'Mozilla/5.0 (deploy-healthcheck)' http://localhost/ > /dev/null
docker compose exec -T -e SCOPE="$scope" -e RETRY="$retry" -e SINCE="$start" api python -u - < scripts/check-roadrun-refresh.py
date -u +%FT%TZ > "$marker-$scope"
echo "REPORT $scope complete"
