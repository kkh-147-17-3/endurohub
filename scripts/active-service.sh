#!/usr/bin/env bash
# Source from the project root. Resolve once so a multi-step job stays on one release.
export COMPOSE_PROFILES=legacy,blue,green
export COMPOSE_REMOVE_ORPHANS=0
if [[ -f nginx/conf.d/active-slot.inc ]]; then
    ACTIVE_SLOT=$(curl -fsS --max-time 8 -A "EnduroHub release check" -D - -o /dev/null http://127.0.0.1/robots.txt |
        awk 'tolower($1)=="x-enduro-slot:" {gsub(/\r/,"",$2); print $2}')
else
    ACTIVE_SLOT=legacy
fi
case "$ACTIVE_SLOT" in
    blue|green) ACTIVE_API=api-$ACTIVE_SLOT; ACTIVE_WEB=web-$ACTIVE_SLOT ;;
    legacy) ACTIVE_API=api; ACTIVE_WEB=web ;;
    *) echo "Cannot identify serving slot" >&2; exit 1 ;;
esac
export ACTIVE_API ACTIVE_WEB
