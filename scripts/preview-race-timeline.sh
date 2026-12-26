#!/usr/bin/env bash
# Run from the Compose project. This only previews changes, even with --llm.
set -euo pipefail
source scripts/active-service.sh
year="${1:?year required}"
[[ "$year" =~ ^20[0-9]{2}$ && $# -le 2 && ( $# -eq 1 || "$2" == --llm ) ]] || exit 2
work=$(mktemp -d "${TMPDIR:-/tmp}/race-timeline-$year.XXXXXXXX")
name=$(basename "$work")
remote="/tmp/$name"
echo "Local output $work"
docker compose exec -T "$ACTIVE_API" python manage.py export_timeline_races "$year" "$remote.json"
docker compose cp "${ACTIVE_API}:$remote.json" "$work/races.json"
docker compose cp "$work/races.json" "crawler-worker:$remote.json"
docker compose exec -T crawler-worker python -m crawler.timeline "$remote.json" "$remote" --year "$year" "${@:2}"
docker compose cp "crawler-worker:$remote/." "$work/"
docker compose cp "$work/events.jsonl" "${ACTIVE_API}:$remote.jsonl"
docker compose exec -T "$ACTIVE_API" python manage.py import_timeline "$remote.jsonl"
echo "Review input in API container $remote.jsonl"
