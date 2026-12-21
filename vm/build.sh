#!/bin/bash
set -eu
out=$1
docker=$2
mkdir -p "$out"
flag=""
if [ "${3:-}" = "--tideglass" ]; then flag="-DTIDEGLASS"; fi
if [ "${REBIRTH_BACKEND:-apple}" = apple ]; then
swiftc vm/Launch.swift -o "$out/guest"
codesign -s - --force --entitlements vm/entitlements.plist "$out/guest"
fi
"$docker" run --rm --network none genesis-c-base:local cat /boot/vmlinuz-virt | python3 -c 'import sys,struct,zlib
b=sys.stdin.buffer.read()
assert b[4:8]==b"zimg" and b[24:28]==b"gzip"
k=zlib.decompress(b[struct.unpack_from("<I",b,8)[0]:],31)
assert k[56:60]==b"ARM\x64"
sys.stdout.buffer.write(k)' > "$out/Image"
"$docker" run -i --rm --network none -e "EXTRA=$flag" genesis-c-base:local sh -ec '
mkdir -p /rootfs/dev /rootfs/build/usr/bin /rootfs/build/tmp /rootfs/build/lib /rootfs/build/usr/lib
gcc $EXTRA -O2 -Wall -Werror -static -x c -o /rootfs/init -
cd /rootfs/build
for file in /usr/bin/gcc /usr/bin/as /usr/bin/ld /usr/bin/objcopy $(gcc -print-prog-name=cc1); do
 mkdir -p .$(dirname "$file")
 cp -L "$file" ".$file"
 for lib in $(ldd "$file" | awk "\$2==\"=>\" {print \$3}"); do cp -L "$lib" ".$lib"; done
done
cp -L /lib/ld-musl-aarch64.so.1 lib/
ln -sf ld-musl-aarch64.so.1 lib/libc.musl-aarch64.so.1
chmod 700 tmp; chown 65534:65534 tmp
cd /rootfs; find . | cpio -o -H newc' < vm/init.c > "$out/root.cpio"
