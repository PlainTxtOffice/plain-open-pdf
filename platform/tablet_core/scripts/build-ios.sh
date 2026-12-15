#!/bin/bash
# Builds the tablet core for the iPad app: a static library for iPad and one
# for the Simulator, packed with the C header into
# platform/ios/Frameworks/PlainOpenPDFCore.xcframework, which the Xcode
# project links. The framework is not committed: run this on the Mac after
# cloning and after any change to the tablet core or the engines.
#
# Needs: Xcode, and rustup with the aarch64-apple-ios and
# aarch64-apple-ios-sim targets (`brew install rustup`).
set -euo pipefail

core="$(cd "$(dirname "$0")/.." && pwd)"
ios="$(cd "$core/../ios" && pwd)"

# Homebrew's rustup is keg-only, so it is not on PATH by default.
export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"

# The repository is usually on a network share; compile on the Mac's own disk.
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$HOME/Library/Caches/plain-open-pdf/tablet-core-target}"

# The app's minimum iPadOS version; keep it equal to IPHONEOS_DEPLOYMENT_TARGET.
export IPHONEOS_DEPLOYMENT_TARGET=18.0

cd "$core"
libraries=()
for target in aarch64-apple-ios aarch64-apple-ios-sim; do
    cargo build --release --locked -p plain_open_pdf_core_c --target "$target"
    libraries+=(-library "$CARGO_TARGET_DIR/$target/release/libplain_open_pdf_core.a"
        -headers "$core/ffi_c/include")
done

framework="$ios/Frameworks/PlainOpenPDFCore.xcframework"
mkdir -p "$ios/Frameworks"
if [ -d "$framework" ]; then
    rm -r "$framework"
fi
xcodebuild -create-xcframework "${libraries[@]}" -output "$framework"
du -sh "$framework"
