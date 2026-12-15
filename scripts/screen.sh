#!/usr/bin/env bash
# Screen every tiffinfo option set for coverage (part B). For each of
# the 768 option sets i, write the edges it reaches on the 13 seeds to
# results/screen/c/i.txt, and on a missing file to results/screen/p/i.txt.
# Run inside the AFL++ container: use `make screen-docker`.
set -euo pipefail
export LC_ALL=C

TIFFINFO=${TIFFINFO:-third_party/tiff-3.9.7/tools/tiffinfo}
SEEDS=seeds
OUT=results/screen
MISSING=/nonexistent.tif
TIMEOUT_MS=2000
WORK=results/screen.tmp

FLAGS=(-D -i -c -d -r -s -w -z)
FILLS=("" lsb2msb msb2lsb)

die() {
	echo "screen.sh: $*" >&2
	exit "${DIE_CODE:-1}"
}

command -v afl-showmap >/dev/null || die "afl-showmap not found: run inside the container (make screen-docker)"
test -x "$TIFFINFO" || die "missing $TIFFINFO: run 'make tiffinfo' first"

shopt -s nullglob
seeds=("$SEEDS"/*.tif)
test "${#seeds[@]}" -eq 13 || die "expected 13 seeds in $SEEDS/, got ${#seeds[@]}"
test ! -e "$MISSING" || die "$MISSING exists, so the p/ runs would read a real file"

# Fill the array opts with the options of option set $1 (0..767).
build_opts() {
	local i=$1
	local m=$((i / 3)) f=$((i % 3))
	local b
	opts=()
	for b in 0 1 2 3 4 5 6 7; do
		if (((m >> b) & 1)); then
			opts+=("${FLAGS[b]}")
		fi
	done
	if ((f > 0)); then
		opts+=(-f "${FILLS[f]}")
	fi
}

# Print the edge IDs tiffinfo reaches with options opts on file $2.
# $1 is a scratch file for afl-showmap's map.
edges() {
	local map=$1 input=$2 rc=0
	rm -f "$map"
	afl-showmap -q -t "$TIMEOUT_MS" -o "$map" -- "$TIFFINFO" "${opts[@]}" "$input" || rc=$?
	test "$rc" -eq 0 || die "opts '${opts[*]}' on $input: afl-showmap exit $rc (crash or timeout)"
	test -s "$map" || die "opts '${opts[*]}' on $input: empty map"
	cut -d: -f1 "$map"
}

# Measure option set $1: edges on all seeds -> c/$1.txt,
# edges on the missing file -> p/$1.txt.
run_one() {
	local i=$1 seed
	build_opts "$i"
	tmp=$(mktemp -d)
	trap 'rm -rf "$tmp"' EXIT
	for seed in "${seeds[@]}"; do
		edges "$tmp/map" "$seed" >>"$tmp/c"
	done
	edges "$tmp/map" "$MISSING" >"$tmp/p"
	{
		echo "#${opts[*]}"
		sort -u "$tmp/c"
	} >"$WORK/c/$i.txt"
	{
		echo "#${opts[*]}"
		sort -u "$tmp/p"
	} >"$WORK/p/$i.txt"
	rm -rf "$tmp"
}

# Worker mode: xargs runs this script once per option set.
if [[ ${1-} == --one ]]; then
	DIE_CODE=255
	run_one "$2"
	exit 0
fi

rm -rf "$WORK"
mkdir -p "$WORK/c" "$WORK/p"

seq 0 767 | xargs -P "$(nproc)" -n 1 bash "$0" --one || die "screening stopped: see the error above"

for d in c p; do
	files=("$WORK/$d"/*.txt)
	test "${#files[@]}" -eq 768 || die "expected 768 files in $WORK/$d, got ${#files[@]}"
done
for f in "$WORK"/c/*.txt; do
	test "$(wc -l <"$f")" -gt 1 || die "$f has no edges"
done

rm -rf "$OUT"
mv "$WORK" "$OUT"

echo "screen: 768 option sets written to $OUT/c and $OUT/p"
