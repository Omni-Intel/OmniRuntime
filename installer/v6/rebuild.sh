#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
export TMPDIR="$PWD/temp"
mkdir -p "$TMPDIR"
target="${1:-repro}"
test ! -e "$target"
python3.12 -ISB builder.py "$target"
python3.12 -ISB makehost.py "$target"
diff -qr out "$target"
echo "PASS byte identical engine + hosts + API lock"
