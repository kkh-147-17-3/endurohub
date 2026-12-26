#!/usr/bin/env bash
# Run only from a verified deployment. No fee/image proposal is approved here.
set -euo pipefail
source scripts/active-service.sh
umask 077
export COMPOSE_REMOVE_ORPHANS=0
revision=${1:?release}
scope=${2:?scope}
[[ "$revision" =~ ^[0-9a-f]{40}$ && "$scope" =~ ^(sample|remaining)$ ]]
test "$(git rev-parse HEAD)" = "$revision"
test "$(cat .deploy-backups/last-successful-commit)" = "$revision"
docker compose exec -T "$ACTIVE_API" python manage.py migrate --check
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
followup=""
if [[ "$scope" == sample && "$(git log -1 --format=%s)" == *"[recheck-enrichment-sample]"* ]]; then
    # One remaining timeout from run 51567172322. Do not re-bill other official sites.
    retry="811"
fi
# This rollout visits the original review cohort first within the normal eligible list.
# Never force an ineligible race back into the queue or charge for a duplicate pass.
cohort=""
original='143 462 559 624 710 711 712 713 715 716 717 719 722 724 727 729 730 731 732 734 739 741 743 744 745 750 752 753 754 755 757 758 762 765 768 769 771 772 774 776 777 779 780 781 782 783 784 794 796 797 800 801 802 803 808 810 811 812 813 814 815'
if [[ "$scope" == sample && "$(git log -1 --format=%s)" == *"[identity-followup-20261226]"* ]]; then
    retry="624 716 727 752 802"
    cohort="$retry"
    followup=browser
elif [[ "$scope" == sample && "$(git log -1 --format=%s)" == *"[identity-repeat-20261226]"* ]]; then
    # Verify repeat navigation on already enriched rows without replaying browser evidence.
    retry="712 729 800"
    cohort="$retry"
    followup=repeat
elif [[ "$scope" == sample && "$(git log -1 --format=%s)" == *"[identity-images-20261226]"* ]]; then
    # Only the verified image gap. The usual eligibility and field guards still apply.
    retry="800"
    cohort="$retry"
    followup=images
fi
if [[ "$scope" == remaining && "$(git log -1 --format=%s)" == *"[identity-61]"* ]]; then
    cohort="$original"
fi
start=$(date -u +%FT%TZ)
if [ "$followup" = browser ]; then
    docker compose exec -T crawler-worker python -u - < scripts/curation/identity_followup.py
else
docker compose exec -T -e SCOPE="$scope" -e RETRY="$retry" -e COHORT="$cohort" crawler-worker python -u - <<'PY'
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
cohort = set(map(int, os.environ['COHORT'].split()))
for item in os.environ['RETRY'].split():
    race = next((r for r in targets if r['id'] == int(item)), None)
    if race:
        selected.append(race)
    else:
        print("REPORT no longer eligible", item)
if cohort:
    selected.sort(key=lambda race: race['id'] not in cohort)
    print("REPORT ineligible cohort", sorted(cohort.difference(r['id'] for r in selected)))
print("REPORT eligible", len(targets), "selected", len(selected), "sample", probe)
summary = Counter()
size = 1 if os.environ['RETRY'] else 8
for start in range(0, len(selected), size):
    batch = selected[start:start + size]
    print('REPORT batch', [r['id'] for r in batch], int(time.time()))
    summary.update(enrich.run_targets(batch, dry_run=False))
    print('REPORT processed', dict(summary))
if cohort and os.environ["RETRY"] and summary["errors"]:
    raise RuntimeError("Review failed targets before retrying")
PY
fi
docker compose exec -T -e SINCE="$start" -e RETRY="$retry" -e FOLLOWUP="$followup" "$ACTIVE_API" python -u - <<'PY'
import django, os, json
from collections import Counter
from datetime import datetime
django.setup()
from races.models import Race, RacePendingChange
from races.services.enrichment import confirmed_fields
since = datetime.fromisoformat(os.environ['SINCE'].replace('Z', '+00:00'))
proposals = RacePendingChange.objects.filter(status='pending', created_at__gte=since, source__in=['organizer','crawler'])
print("REPORT queued", dict(Counter(proposals.values_list('field_name', flat=True))))
if os.environ['FOLLOWUP']:
    # The cohort report below exposes only field names, guard states and result codes.
    raise SystemExit(0)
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
docker compose exec -T -e SCOPE="$scope" -e RETRY="$retry" -e SINCE="$start" -e COHORT="$cohort" "$ACTIVE_API" python -u - < scripts/check-roadrun-refresh.py
if [ -n "$cohort" ]; then
    docker compose exec -T -e SINCE="$start" -e COHORT="$cohort" "$ACTIVE_API" python -u - < scripts/report-enrichment.py
fi
if [ -n "$followup" ]; then
    # Re-read the full cohort from the beginning of the first 100-race pass.
    docker compose exec -T -e SINCE=2026-12-24T15:40:00Z -e COHORT="$original" "$ACTIVE_API" python -u - \
        < scripts/report-enrichment.py | sed 's/^REPORT cohort /REPORT final_cohort /'
fi
date -u +%FT%TZ > "$marker-$scope"
echo "REPORT $scope complete"
