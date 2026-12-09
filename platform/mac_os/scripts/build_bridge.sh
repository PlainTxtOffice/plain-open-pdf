#!/bin/bash
# Builds the engine bridge for the macOS app: a static library for Apple
# silicon, packed with its C header into
# platform/mac_os/Frameworks/PlainOpenPDFBridge.xcframework, which the Xcode
# project links. The framework is not committed: run this on the Mac after
# cloning and after any change to the bridge or the engines.
#
# Needs: Xcode, and rustup with the aarch64-apple-darwin target
# (`brew install rustup`).
set -euo pipefail

project="$(cd "$(dirname "$0")/.." && pwd)"
bridge="$project/engine_bridge"
target=aarch64-apple-darwin

# Homebrew's rustup is keg-only, so it is not on PATH by default.
export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"

# The repository is usually on a network share; compile on the Mac's own disk.
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$HOME/Library/Caches/plain-open-pdf/mac-os-bridge-target}"

# The app's minimum macOS version; keep it equal to MACOSX_DEPLOYMENT_TARGET
# in the Xcode project. scripts/ci.sh sets a lower one to test an older Mac.
export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-27.2}"

cd "$bridge"
cargo build --release --locked --target "$target"

# Pack the framework on the Mac's own disk, then copy it into the project.
# Deleting the old one in place fails on a network share while Xcode has the
# library open ("Directory not empty").
packed="$CARGO_TARGET_DIR/PlainOpenPDFBridge.xcframework"
rm -rf "$packed"
xcodebuild -create-xcframework     -library "$CARGO_TARGET_DIR/$target/release/libplain_open_pdf_bridge.a"     -headers "$bridge/include"     -output "$packed"

framework="$project/Frameworks/PlainOpenPDFBridge.xcframework"
mkdir -p "$framework"
# A file Xcode still holds stays behind on the share as .smbdelete*; leave it.
rsync -a --delete --exclude '.smbdelete*' "$packed/" "$framework/"
du -sh "$framework"
