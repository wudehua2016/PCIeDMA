#!/bin/bash
set -e

SRC="$(cd "$(dirname "$0")" && pwd)"
WORK="${WORK:-/tmp/opencode}"
LIBC="${LIBC:-/home/riscv/how2heap/glibc-all-in-one/libs/2.31-0ubuntu9.18_amd64}"

mkdir -p "$WORK"
cp -f "$SRC"/*.py "$SRC"/*.c "$SRC"/*.h "$SRC"/*.s "$SRC"/*.js "$SRC"/*.conf "$WORK"/
cd "$WORK"

if [ ! -x "$LIBC/ld-linux-x86-64.so.2" ]; then
    echo "missing 2.31 loader: $LIBC" >&2
    exit 1
fi
command -v patchelf >/dev/null || { echo "install patchelf" >&2; exit 1; }

echo "[1/5] shim / flush / busy"
gcc -shared -fPIC -O2 -o libshim.so shim.c -ldl
gcc -O2 -o flush_prog flush_prog.c
gcc -O2 -o busy busy.c
gcc -O0 -o busy_mmap busy_mmap.c

echo "[2/5] heap attacks / controls (glibc 2.31)"
for n in tcache fastbin; do
    gcc -g -O0 -o a_$n w_$n.c -ldl
    patchelf --set-interpreter "$LIBC/ld-linux-x86-64.so.2" --set-rpath "$LIBC" a_$n
done
for n in unlink spirit largebin; do
    gcc -g -O0 -o a_$n a_$n.c -ldl
    patchelf --set-interpreter "$LIBC/ld-linux-x86-64.so.2" --set-rpath "$LIBC" a_$n
done
for n in idle benign benign_fb; do
    gcc -g -O0 -o w_$n w_$n.c -ldl
    patchelf --set-interpreter "$LIBC/ld-linux-x86-64.so.2" --set-rpath "$LIBC" w_$n
done

echo "[3/5] overflowme hold"
as -g -o overflowme_hold.o overflowme_hold.s
gcc -no-pie -o overflowme_hold overflowme_hold.o
rm -f overflowme_hold.o

echo "[4/5] test data"
mkdir -p httpdir
if [ ! -f httpdir/big.bin ]; then
    dd if=/dev/zero of=httpdir/big.bin bs=1M count=50 status=none
fi
if [ ! -f benign_big.txt ]; then
    awk 'BEGIN{for(i=0;i<12000000;i++) print (i*2654435761)%1000000007}' > benign_big.txt
fi

echo "[5/5] done"
ls -l libshim.so flush_prog busy busy_mmap a_tcache a_fastbin a_unlink a_spirit a_largebin w_idle w_benign w_benign_fb overflowme_hold
