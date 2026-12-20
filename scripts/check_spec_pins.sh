#!/usr/bin/env bash
# Compare files with the pin file. Never writes pins: the coordinator does, on the property owner's approval.
# Usage: check_spec_pins.sh ROOT PINS [FILE...]
#   PINS is `sha256sum` output, relative to ROOT or absolute.
#   Each FILE, named as PINS names it, must be listed in PINS.
# Exit: 0 pins match, 1 mismatch or unpinned FILE, 2 usage.
# Adapted from hao-ai-lab/vstack scripts/check_spec_pins.sh (MIT, see ../NOTICE.md).
set -uo pipefail
if (($# < 2)); then
	echo 'Usage: check_spec_pins.sh ROOT PINS [FILE...]' >&2; exit 2
fi
cd "$1" || exit 1
pins=$2; shift 2
if [ ! -f "$pins" ] || ! awk '
	!(length($0) > 66 && substr($0, 1, 64) ~ /^[0-9a-fA-F]+$/ && substr($0, 65, 2) ~ /^ [ *]$/) { bad = 1 }
	END { exit (NR == 0 || bad) }
' "$pins"; then
	echo "SPEC PIN MISMATCH: $pins is missing, empty, or malformed; run invalid" >&2
	exit 1
fi
for f in "$@"; do
	# A pin line is 64 hex digits, two separator characters, then the name.
	# Pass f via ENVIRON so backslashes in filenames are not expanded by awk -v.
	if ! F="$f" awk 'substr($0, 67) == ENVIRON["F"] { found = 1 } END { exit !found }' "$pins"; then
		echo "SPEC PIN MISSING: $f is not listed in $pins; run invalid" >&2; exit 1
	fi
done
if command -v sha256sum >/dev/null 2>&1; then
	check_cmd=(sha256sum --check --strict --quiet "$pins")
elif command -v shasum >/dev/null 2>&1; then
	check_cmd=(shasum -a 256 --check --quiet "$pins")
else
	echo 'ERROR: neither sha256sum nor shasum found on PATH' >&2
	exit 2
fi
if "${check_cmd[@]}"; then
	count=$(awk 'END { print NR }' "$pins")
	echo "spec pins OK ($count files)"
else
	echo 'SPEC PIN MISMATCH: run invalid; property-owner decision and coordinator re-pin required' >&2
	exit 1
fi
