#!/bin/bash
set -euo pipefail
test -z "$(git status --porcelain --ignored)"
case "$PWD" in /tmp/*|/private/tmp/*) ;; *) echo 'Use an isolated mktemp worktree in /tmp'; exit 1;; esac
export PYTHONNOUSERSITE=1 PYTHONHASHSEED=0 PIP_DISABLE_PIP_VERSION_CHECK=1
unset PYTHONPATH PYTHONHOME
T=$(mktemp -d /tmp/s2b.XXXXXXXX)
echo "$T"
curl -fsSL https://www.python.org/ftp/python/3.14.11/python-3.14.11-macos11.pkg -o "$T/python.pkg"
echo "ce89b7aaf6567e80fb08ff2e99626c5779ebf40cba81bcae477060a4b7eefbf9  $T/python.pkg" | shasum -a 256 -c -
pkgutil --check-signature "$T/python.pkg" | grep 'Python Software Foundation (BMM5U3QVKW)'
pkgutil --expand-full "$T/python.pkg" "$T/expanded"
mv "$T/expanded/Python_Framework.pkg/Payload" "$T/Python.framework"
base="$T/Python.framework/Versions/3.14"
zstd=("$base"/lib/python3.14/lib-dynload/_zstd.*.so)
install_name_tool -change /Library/Frameworks/Python.framework/Versions/3.14/lib/libzstd.1.dylib "$base/lib/libzstd.1.dylib" "${zstd[0]}"
codesign -f -s - "${zstd[0]}"
for file in "$base/bin/python3.14" "$base/Resources/Python.app/Contents/MacOS/Python"; do
    install_name_tool -change /Library/Frameworks/Python.framework/Versions/3.14/Python "$base/Python" "$file"
    codesign -f -s - "$file"
done
for file in "$base/lib/libssl.3.dylib" "$base"/lib/python3.14/lib-dynload/{_ssl,_hashlib}.*.so; do
    for lib in libssl.3.dylib libcrypto.3.dylib; do
        install_name_tool -change "/Library/Frameworks/Python.framework/Versions/3.14/lib/$lib" "$base/lib/$lib" "$file"
    done
    codesign -f -s - "$file"
done
"$base/bin/python3.14" -m venv .venv
source .venv/bin/activate
python -c 'import sys,ssl,zlib;print(sys.version,sys.base_prefix)'
export MACOSX_DEPLOYMENT_TARGET=13.0 ARCHFLAGS="-arch x86_64 -arch arm64"
export CFLAGS="$ARCHFLAGS -g0 -ffile-prefix-map=$PWD=." LDFLAGS="$ARCHFLAGS"
grep -E '^(setuptools|packaging|pip|cython)==' scripts/universal.lock > .venv/seed.txt
python -m pip install --no-cache-dir --require-hashes --no-deps -r .venv/seed.txt
python -m pip install --no-cache-dir --require-hashes --no-deps --no-build-isolation --no-binary=hidapi -r scripts/universal.lock
python -m pip check
python -c 'import hid,subprocess; assert set(subprocess.check_output(["lipo","-archs",hid.__file__]).split()) == {b"x86_64",b"arm64"}'
export PIP_NO_INDEX=1
ruff check .
for suite in bridge dsu usb system_status dashboard menu; do
    python "tests/test_$suite.py"
done
(cd Prototype && python fixtures.py && git diff --exit-code -- Tests/ReportKitTests/reports.json && swift test)
S2B_UNIVERSAL=1 S2B_VENV=.venv CI=true ./build_dmg.sh
git diff --exit-code HEAD
test -z "$(git status --porcelain)"
codesign --verify --deep --strict "dist/Switch2 Bridge.app"
python scripts/universal_audit.py "dist/Switch2 Bridge.app"
hdiutil verify dist/Switch2Bridge-Installer.dmg
shasum -a 256 dist/Switch2Bridge-Installer.dmg
