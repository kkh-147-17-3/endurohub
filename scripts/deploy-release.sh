#!/usr/bin/env bash
set -euo pipefail
case "$1" in deploy|rollback|recover) ;; *) exit 2 ;; esac
# The caller holds fd 9 across checkout and execution. The detached process
# inherits the same lock, even if the Actions SSH connection disappears.
flock -n 9
log=$(mktemp .deploy-backups/rollout.XXXXXXXX)
nohup python3 -u -B scripts/blue_green.py "$1" >"$log" 2>&1 </dev/null &
status=0
wait "$!" || status=$?
grep -E '^(RELEASE|CAPACITY|READY|ROUTING|ROLLBACK|PROBE|COMMITTED|RECOVERED|RETIRED|No application)' "$log" || true
if (( status )); then
    tail -n 40 "$log"
fi
exit "$status"
