#!/bin/bash
# Builds the engine bridge for the macOS app: a static library for Apple
# silicon, packed with its C header into
# platform/mac_os/Frameworks/PlainOpenPDFBridge.xcframework, which the Xcode
# project links. The framework is not committed: run this on the Mac after
# cloning, after any change to the bridge or the engines, and after changing
# the app's minimum macOS version.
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

# The library is built for the app's minimum macOS version, read from the
# Xcode project so the two cannot differ. scripts/ci.sh sets a lower one to
# test an older Mac.
minimum="$(grep -m 1 -o '"MACOSX_DEPLOYMENT_TARGET": "[0-9.]*"' "$project/PlainOpenPDF.xcodeproj/project.xcproj" |
    grep -o '[0-9][0-9.]*')"
if [[ -z "$minimum" ]]; then
    echo "MACOSX_DEPLOYMENT_TARGET was not found in the Xcode project." >&2
    exit 1
fi
export MACOSX_DEPLOYMENT_TARGET="${MACOSX_DEPLOYMENT_TARGET:-$minimum}"

# Cargo does not rebuild when only the macOS version changes, so the last
# version built for is kept beside the build and a change clears the build.
stamp="$CARGO_TARGET_DIR/$target/bridge-macos-version"
if [[ -d "$CARGO_TARGET_DIR/$target/release" && "$(cat "$stamp" 2>/dev/null)" != "$MACOSX_DEPLOYMENT_TARGET" ]]; then
    echo "Rebuilding for macOS $MACOSX_DEPLOYMENT_TARGET."
    rm -rf "$CARGO_TARGET_DIR/$target/release"
fi

cd "$bridge"
cargo build --release --locked --target "$target"
mkdir -p "$CARGO_TARGET_DIR/$target"
echo "$MACOSX_DEPLOYMENT_TARGET" >"$stamp"

# Stop when any part of the library needs a newer macOS than the app does:
# the linker would only warn, and the app could fail on the older system.
library="$CARGO_TARGET_DIR/$target/release/libplain_open_pdf_bridge.a"
newest="$(otool -l "$library" 2>/dev/null | awk '$1 == "minos" { print $2 }' | sort -V | tail -n 1)"
if [[ -n "$newest" && "$newest" != "$MACOSX_DEPLOYMENT_TARGET" &&
    "$(printf '%s\n%s\n' "$newest" "$MACOSX_DEPLOYMENT_TARGET" | sort -V | tail -n 1)" == "$newest" ]]; then
    echo "The bridge library was built for macOS $newest, newer than $MACOSX_DEPLOYMENT_TARGET." >&2
    exit 1
fi
echo "Bridge library built for macOS ${newest:-$MACOSX_DEPLOYMENT_TARGET} or older."

# Pack the framework on the Mac's own disk, then copy it into the project.
# Deleting the old one in place fails on a network share while Xcode has the
# library open ("Directory not empty").
packed="$CARGO_TARGET_DIR/PlainOpenPDFBridge.xcframework"
rm -rf "$packed"
xcodebuild -create-xcframework -library "$library" -headers "$bridge/include" -output "$packed"

framework="$project/Frameworks/PlainOpenPDFBridge.xcframework"
mkdir -p "$framework"
# A file Xcode still holds stays behind on the share as .smbdelete*; leave it.
rsync -a --delete --exclude '.smbdelete*' "$packed/" "$framework/"
du -sh "$framework"
