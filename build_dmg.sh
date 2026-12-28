#!/bin/bash
#
# Switch2 Bridge - Build DMG
# ==========================

set -e

APP_NAME="Switch2 Bridge"
DMG_NAME="Switch2Bridge-Installer"
VERSION=$(sed -n 's/^APP_VERSION = "\(.*\)".*/\1/p' Switch2Bridge.py)

echo ""
echo "╔═══════════════════════════════════════════════════════════╗"
echo "║          Switch2 Bridge - Build DMG                       ║"
echo "╚═══════════════════════════════════════════════════════════╝"
echo ""

# ─────────────────────────────────────────────────────────────
# 1. Check Python
# ─────────────────────────────────────────────────────────────
echo "📋 Checking requirements..."

if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 required"
    exit 1
fi
echo "   ✓ Python 3"

# ─────────────────────────────────────────────────────────────
# 2. Setup venv
# ─────────────────────────────────────────────────────────────
echo ""
echo "📦 Setting up virtual environment..."

venv_dir="${S2B_VENV:-venv}"
if [ ! -d "$venv_dir" ]; then
    python3 -m venv "$venv_dir"
fi
source "$venv_dir/bin/activate"

pip install --upgrade pip -q
pip install -r requirements-build.txt -q

echo "   ✓ Dependencies installed"

# Build the verified official source; do not rely on Homebrew bottle targets.
./scripts/build_libusb.sh
export S2B_LIBUSB="$(pwd)/third_party_build/prefix/lib/libusb-1.0.0.dylib"
python scripts/collect_notices.py

# ─────────────────────────────────────────────────────────────
# 3. Build .app
# ─────────────────────────────────────────────────────────────
echo ""
echo "🔨 Building application..."

rm -rf build dist

BUILD_LOG="build_py2app.log"
if ! python setup_app.py py2app > "$BUILD_LOG" 2>&1; then
    echo "❌ Build failed — last lines of ${BUILD_LOG}:"
    tail -n 25 "$BUILD_LOG"
    exit 1
fi

if [ ! -d "dist/${APP_NAME}.app" ]; then
    echo "❌ Build failed (no .app produced) — see ${BUILD_LOG}"
    exit 1
fi

echo "   ✓ ${APP_NAME}.app"

# ─────────────────────────────────────────────────────────────
# 4. Create DMG
# ─────────────────────────────────────────────────────────────
echo ""
echo "📀 Creating DMG..."

if [ "${S2B_UNIVERSAL:-0}" = 1 ]; then
    python scripts/universal_audit.py "dist/${APP_NAME}.app" --prepare || exit 1
    codesign --force --deep --sign - "dist/${APP_NAME}.app" || exit 1
    codesign --verify --deep --strict "dist/${APP_NAME}.app" || exit 1
fi

DMG_TMP="dist/dmg_tmp"
rm -rf "$DMG_TMP"
mkdir -p "$DMG_TMP"

# Copy app
cp -R "dist/${APP_NAME}.app" "$DMG_TMP/"
# Notices and exact LGPL source are also retained inside the .app bundle.
cp -R "third_party_build/Notices" "$DMG_TMP/ThirdParty"
test -f "dist/${APP_NAME}.app/Contents/Frameworks/libusb-1.0.0.dylib"
test -f "dist/${APP_NAME}.app/Contents/Resources/Notices/libusb-1.0.30.tar.bz2"
test -n "$(find "dist/${APP_NAME}.app" -name hid.so -print -quit)"

# Symlink to Applications
ln -s /Applications "$DMG_TMP/Applications"

# Create README
cat > "$DMG_TMP/README.txt" << 'README'
Switch2 Bridge - Installation
=============================

1. Drag "Switch2 Bridge" to "Applications"

2. Launch from Applications. The app is not notarized, so the
   first launch is blocked by Gatekeeper:
   - macOS 15 (Sequoia) and later: System Settings →
     Privacy & Security → "Open Anyway", then confirm
   - macOS 13-14: Right-click → Open

3. Choose Connect in the welcome window or menu bar, allow
   Bluetooth when prompted and hold SYNC until the lights flash.

4. Keyboard output starts off. For keyboard control, grant
   Accessibility and enable Keyboard Output while receiving
   input. Mapped keys go to the focused app. DSU works separately.

5. USB is experimental. Physical BLE/USB reconnection and game
   behavior on this version still need controller testing.

Ryujinx Configuration:
  Settings → Input → Keyboard → Pro Controller
  
  A→Z  B→X  X→C  Y→V
  L→Q  R→E  ZL→1  ZR→3
  Sticks: WASD / IJKL

  Default mapping — edit it in
  ~/Library/Application Support/Switch2Bridge/mappings.json
README

# Build DMG
rm -f "dist/${DMG_NAME}.dmg"

hdiutil create \
    -volname "${APP_NAME}" \
    -srcfolder "$DMG_TMP" \
    -ov \
    -format UDZO \
    "dist/${DMG_NAME}.dmg" \
    -quiet

rm -rf "$DMG_TMP"

echo "   ✓ ${DMG_NAME}.dmg"

# ─────────────────────────────────────────────────────────────
# Done!
# ─────────────────────────────────────────────────────────────
echo ""
echo "═══════════════════════════════════════════════════════════"
echo "✅ Build complete!"
echo ""
echo "   📀 dist/${DMG_NAME}.dmg"
echo ""
echo "   To test: open dist/${DMG_NAME}.dmg"
echo "═══════════════════════════════════════════════════════════"
echo ""

# Open in Finder (skip on CI / headless)
if [ -z "${CI:-}" ]; then
    open dist
fi
