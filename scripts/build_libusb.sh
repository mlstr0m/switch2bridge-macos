#!/bin/bash
# Build the pinned official libusb source dynamically for the declared macOS floor.
set -euo pipefail
version=1.0.30
sha=fea36f34f9156400209595e300840767ab1a385ede1dc7ee893015aea9c6dbaf
root="$(cd "$(dirname "$0")/.." && pwd)/third_party_build"
archive="$root/libusb-$version.tar.bz2"
mkdir -p "$root"
if [ ! -f "$archive" ]; then
    curl -fsSL "https://github.com/libusb/libusb/releases/download/v$version/libusb-$version.tar.bz2" -o "$archive.tmp"
    mv "$archive.tmp" "$archive"
fi
echo "$sha  $archive" | shasum -a 256 -c -
if [ ! -d "$root/libusb-$version" ]; then
    tar -xjf "$archive" -C "$root"
fi
prefix="$root/prefix"
if [ ! -f "$prefix/lib/libusb-1.0.0.dylib" ] || grep -q '^#define HAVE_PIPE2 1' "$root/libusb-$version/config.h"; then
    (
        cd "$root/libusb-$version"
        export MACOSX_DEPLOYMENT_TARGET=13.0
        # SDK 27 exposes pipe2 even for older deployment targets.
        export ac_cv_func_pipe2=no
        ./configure --prefix="$prefix" --disable-static --enable-shared --disable-examples-build --disable-tests-build
        make -j"$(sysctl -n hw.logicalcpu)"
        make install
    )
fi
test -f "$prefix/lib/libusb-1.0.0.dylib"
