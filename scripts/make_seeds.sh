#!/usr/bin/env bash
# Create the 13 seed TIFFs in seeds/. Runs inside the AFL++ container,
# after `make tiffinfo` has built libtiff's tools. The output is
# byte-for-byte reproducible; the sha256 list printed at the end
# identifies the seed set.
set -euo pipefail

X=${TIFF_TOOLS:-third_party/tiff-3.9.7/tools}
K=/AFLplusplus/testcases/images/tiff/not_kitty.tiff

for t in "$X/tiffcp" "$X/ppm2tiff"; do
	test -x "$t" || {
		echo "missing $t: run 'make tiffinfo' first" >&2
		exit 1
	}
done
test -f "$K" || {
	echo "missing $K" >&2
	exit 1
}

# Raw PGM/PPM/PBM images live in a temp dir that is removed on exit.
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

python3 -c "import sys; sys.stdout.buffer.write(b'P5\n16 16\n255\n' + bytes(range(256)))" >"$tmp/gray.pgm"
python3 -c "import sys; sys.stdout.buffer.write(b'P6\n8 8\n255\n' + bytes(range(192)))" >"$tmp/rgb.ppm"

python3 -c "import sys; sys.stdout.buffer.write(b'P4\n16 16\n' + (b'\xaa\xaa' + b'\x55\x55') * 8)" >"$tmp/bw.pbm"

# Build into a temp dir; replace seeds/ only after every step succeeded.
s="$tmp/seeds"
mkdir "$s"

# Source 1: the palette image shipped in the AFL++ image.
cp "$K" "$s/pal_zip.tif"
"$X/tiffcp" -c lzw "$K" "$s/pal_lzw.tif"
"$X/tiffcp" -t -w 16 -l 16 "$K" "$s/pal_tile.tif"
"$X/tiffcp" -r 8 "$K" "$s/pal_strips.tif"
"$X/tiffcp" -B "$K" "$s/pal_be.tif"

# Source 2: drawn images. ppm2tiff uses PackBits by default.
"$X/ppm2tiff" "$tmp/gray.pgm" "$s/gray_pb.tif"
"$X/tiffcp" -c lzw:2 "$s/gray_pb.tif" "$s/gray_lzwp.tif"
"$X/ppm2tiff" "$tmp/rgb.ppm" "$s/rgb_pb.tif"
"$X/tiffcp" -c zip:2 "$s/rgb_pb.tif" "$s/rgb_zipp.tif"
"$X/tiffcp" -p separate "$s/rgb_pb.tif" "$s/rgb_planar.tif"
"$X/ppm2tiff" "$tmp/bw.pbm" "$s/bw_pb.tif"
"$X/tiffcp" -c g4 "$s/bw_pb.tif" "$s/bw_g4.tif"
"$X/tiffcp" -c g3:2d "$s/bw_pb.tif" "$s/bw_g32d.tif"

n=$(ls "$s" | wc -l)
test "$n" -eq 13 || {
	echo "expected 13 seeds, got $n" >&2
	exit 1
}

rm -rf seeds
mv "$s" seeds
(cd seeds && sha256sum *.tif)
