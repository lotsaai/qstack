#!/usr/bin/env bash
# Count how often each required spec action occurs in ITF traces written by `quint run --mbt`.
# Usage: trace_coverage.sh ACTIONS_FILE TRACE.itf.json...
#   ACTIONS_FILE lists one required action name per line.
# Exit: 0 every required action occurs, 1 an action never occurs or a state names no action,
#       2 usage or unreadable input.
# shortcut: counts actions only, not boundary conditions; cover those with observations until Quint reports coverage itself.
set -uo pipefail
if (($# < 2)); then
	echo 'Usage: trace_coverage.sh ACTIONS_FILE TRACE.itf.json...' >&2; exit 2
fi
actions=$1; shift
[ -s "$actions" ] || {
	echo "no required actions in $actions" >&2; exit 2
}
taken=$(jq -r '.states[] | ."mbt::actionTaken"' "$@") || {
	echo 'unreadable trace' >&2; exit 2
}
if grep -qx null <<<"$taken"; then
	echo 'TRACE COVERAGE FAIL: a state has no mbt::actionTaken; generate the traces with --mbt' >&2; exit 1
fi
missing=0
while IFS= read -r a || [ -n "$a" ]; do
	[ -n "$a" ] || continue
	n=$(grep -cxF -- "$a" <<<"$taken")
	printf '%6d  %s\n' "$n" "$a"
	[ "$n" -gt 0 ] || missing=1
done <"$actions"
if ((missing)); then
	echo 'TRACE COVERAGE FAIL: a required action never occurs' >&2; exit 1
fi
echo "trace coverage OK ($# traces)"
