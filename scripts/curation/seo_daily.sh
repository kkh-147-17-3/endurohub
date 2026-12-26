#!/usr/bin/env bash
set -euo pipefail
umask 077
export PATH="/usr/local/bin:/usr/bin:/bin:$PATH"
mkdir -p .deploy-backups/seo
exec 8>.deploy-backups/seo/daily.lock
flock -n 8 || exit 0
if [[ "$(git rev-parse HEAD)" != "$(cat .deploy-backups/last-successful-commit)" ]]; then
    echo "Deployment revision mismatch, retry later" >&2
    exit 1
fi
source scripts/active-service.sh
exec timeout 28m python3 -B scripts/curation/seo_daily.py "${1:-tick}"
