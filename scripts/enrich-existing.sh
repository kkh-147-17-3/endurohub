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
# The 08:00 KST worker runs the full pass. Repair historical labels first and
# record the cutoff so the follow-up only collects gaps in the worker's report.
if [[ "$scope" == sample && "$(git log -1 --format=%s)" == *"[fee-maintenance-20261227]"* ]]; then
    docker compose exec -T "$ACTIVE_API" python manage.py repair_fee_reviews
    docker compose exec -T "$ACTIVE_API" python manage.py repair_fee_reviews --apply
    docker compose exec -T "$ACTIVE_API" python manage.py repair_fee_reviews | tee /dev/stderr | grep -q '^dry-run eligible=0 '
    date -u +%FT%TZ | tee "$marker-$scope"
    echo "REPORT fee maintenance complete"
    exit 0
fi
retry=""
followup=""
road_control=""
cohort_since=2026-12-24T15:40:00Z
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
elif [[ "$scope" == sample && "$(git log -1 --format=%s)" == *"[identity-dialog-20261226]"* ]]; then
    # The first pass didn't see the collapsed FAQ. Never repeat the paid cohort.
    previous=$(git log -1 --format=%H --fixed-strings --grep='[enrich-existing-20261224]' HEAD^)
    [[ "$previous" =~ ^[0-9a-f]{40}$ ]]
    parent=".deploy-backups/enrichment-$previous"
    cohort_since=$(cat "$parent-sample")
    test -n "$cohort_since"
    if [ ! -f "$parent-remaining" ]; then
        # Job 160607646367 completed all batches and the Roadrun guard before
        # failing on timestamp comparison in the final read-only report.
        test "$previous" = "cae9db52d024877c3f9d4bf2de154189820bfaf2"
        collected='143 462 559 624 710 711 712 713 715 716 717 719 720 721 722 723 724 726 727 728 729 730 731 732 733 734 735 736 737 738 739 740 741 742 743 744 745 746 747 748 749 750 751 752 753 754 755 756 758 759 760 761 762 763 765 766 767 768 769 770 771 772 773 774 775 776 777 778 779 780 781 782 783 784 788 789 790 794 795 796 797 798 799 800 801 802 803 804 805 806 807 808 809 810 811 812 813 814 815'
        docker compose exec -T -e REQUIRE_FRESH=1 -e SINCE="$cohort_since" -e COHORT="$collected" \
            "$ACTIVE_API" python -u - < scripts/report-enrichment.py | sed 's/^REPORT cohort /REPORT recovered /'
    fi
    retry="712"
    cohort="$retry"
    followup=dialog
    # A pending team event has no approved fields. Keep the live official-overlap
    # check by including a known official race in the Roadrun comparison alone.
    road_control="597"
fi
if [[ "$scope" == remaining && "$(git log -1 --format=%s)" == *"[identity-61]"* ]]; then
    cohort="$original"
fi
if [[ "$scope" == remaining && "$(git log -1 --format=%s)" == *"[verify-browser]"* ]]; then
    # Prioritize eligible targets only. An event that has ended is never passed to the write path.
    cohort="716 804 624"
    docker compose exec -T crawler-worker python -u - 624 '2026-코리아-시즌-레이스' \
        < scripts/curation/check_finished_notice.py
fi
start=$(date -u +%FT%TZ)
completed=""
fee_reviews=""
if [[ "$(git log -1 --format=%s)" == *"[fee-audit-20261227]"* ]]; then
    # The parent ran the backed-up repair just before the regular 08:00 pass.
    parent=$(git rev-parse HEAD^)
    [[ "$parent" =~ ^[0-9a-f]{40}$ ]]
    start=$(cat ".deploy-backups/enrichment-$parent-sample")
    [[ "$start" =~ ^[0-9T:Z-]+$ ]]
    # Never start a second paid pass alongside a running or reserved daily task.
    targets=$(docker compose exec -T -e WAIT_FOR_DAILY=1 crawler-worker python -u - <<'PY'
import socket, time
from crawler.celery_app import app
from crawler import enrich

worker = 'celery@' + socket.gethostname()
inspect = app.control.inspect(destination=[worker], timeout=8)
for _ in range(240):
    reserved = inspect.reserved() or {}
    active = inspect.active() or {}
    if worker not in active or worker not in reserved:
        raise RuntimeError("Crawler worker did not confirm its state")
    if not any(t["name"] == "crawler.enrich" for t in active[worker] + reserved[worker]):
        break
    time.sleep(30)
else:
    raise RuntimeError("Daily worker is still running")
targets = enrich.fetch_targets(1000)
if not 0 < len(targets) < 1000:
    raise RuntimeError("Unexpected enrichment target count")
print(*(r["id"] for r in targets))
PY
)
    [[ "$targets" =~ ^[0-9]+(\ [0-9]+)*$ ]]
    completed=$(docker compose exec -T -e SINCE="$start" -e COHORT="$targets" -e COMPLETED_IDS=1 \
        "$ACTIVE_API" python -u - < scripts/report-enrichment.py)
    [[ -z "$completed" || "$completed" =~ ^[0-9]+(\ [0-9]+)*$ ]]
    echo "REPORT completed after repair $start: $completed"
    if [ "$scope" = remaining ]; then
        cohort="794 812"
        fee_reviews="2501 2502"
    fi
fi
if [ "$followup" = browser ]; then
    docker compose exec -T crawler-worker python -u - < scripts/curation/identity_followup.py
else
docker compose exec -T -e SCOPE="$scope" -e RETRY="$retry" -e COHORT="$cohort" -e COMPLETED="$completed" crawler-worker python -u - <<'PY'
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
completed = set(map(int, os.environ['COMPLETED'].split()))
if completed:
    print('REPORT scheduled', [r['id'] for r in selected if r['id'] in completed])
    selected = [r for r in selected if r['id'] not in completed]
cohort = set(map(int, os.environ['COHORT'].split()))
for item in os.environ['RETRY'].split():
    race = next((r for r in targets if r['id'] == int(item)), None)
    if race:
        selected.append(race)
    else:
        print("REPORT no longer eligible", item)
if cohort:
    selected.sort(key=lambda race: race['id'] not in cohort)
    print("REPORT ineligible cohort", sorted(cohort.difference(completed).difference(r['id'] for r in selected)))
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
docker compose exec -T -e SCOPE="$scope" -e RETRY="$retry${road_control:+ $road_control}" -e SINCE="$start" \
    -e COHORT="$cohort${road_control:+ $road_control}" "$ACTIVE_API" python -u - < scripts/check-roadrun-refresh.py
if [ -n "$cohort" ]; then
    docker compose exec -T -e SINCE="$start" -e COHORT="$cohort" -e FEE_REVIEWS="$fee_reviews" \
        "$ACTIVE_API" python -u - < scripts/report-enrichment.py
fi
if [ -n "$followup" ]; then
    # Re-read the full cohort since the original collection, without scheduling it again.
    docker compose exec -T -e SINCE="$cohort_since" -e COHORT="$original" "$ACTIVE_API" python -u - \
        < scripts/report-enrichment.py | sed 's/^REPORT cohort /REPORT final_cohort /'
fi
date -u +%FT%TZ > "$marker-$scope"
echo "REPORT $scope complete"
