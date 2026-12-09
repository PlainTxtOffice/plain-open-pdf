#!/usr/bin/env bash
# Builds and tests the native macOS app: the engine bridge's Rust checks, the
# Swift format check, and the app's unit tests. The GitHub workflow runs it on
# a hosted Mac, and it runs the same way on a Mac at home.
#
# Its use is testing the app on another macOS version. When the Mac it runs on
# is older than the project's minimum macOS, the bridge and the app are built
# for that Mac's version, so the tests show whether the minimum can be lowered.
#
# Needs Xcode 27.2 or later (the project is in Xcode's text format) and rustup.
#
# Environment:
#   MAC_SLOT_SCRIPT  path of the ios-dev plugin's mac_slot.sh. Set it on the
#                    owner's Mac so the test run waits for a run slot.
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "Run the macOS checks on a Mac." >&2
    exit 1
fi

# True when version $1 is older than version $2.
older_than() {
    [[ "$1" != "$2" && "$(printf '%s\n%s\n' "$1" "$2" | sort -V | head -n 1)" == "$1" ]]
}

xcode_version() {
    xcodebuild -version 2>/dev/null | awk '/^Xcode/ { print $2 }'
}

# The project file's format needs Xcode 27.2. A hosted Mac may default to an
# older Xcode and keep newer ones beside it.
if older_than "$(xcode_version)" 27.2; then
    for candidate in /Applications/Xcode_27.[2-9]*.app /Applications/Xcode_2[8-9]*.app; do
        if [[ -d "$candidate/Contents/Developer" ]]; then
            export DEVELOPER_DIR="$candidate/Contents/Developer"
        fi
    done
fi
if older_than "$(xcode_version)" 27.2; then
    echo "Xcode 27.2 or later is needed; found $(xcode_version)." >&2
    exit 1
fi

host="$(sw_vers -productVersion | awk -F. '{ print $1 "." $2 }')"
minimum="$(grep -m 1 -o '"MACOSX_DEPLOYMENT_TARGET": "[0-9.]*"' PlainOpenPDF.xcodeproj/project.xcproj |
    grep -o '[0-9][0-9.]*')"
settings=(CODE_SIGN_IDENTITY=- CODE_SIGN_STYLE=Manual DEVELOPMENT_TEAM=)
if older_than "$host" "$minimum"; then
    echo "This Mac runs macOS $host, older than the project's minimum $minimum: building for $host."
    export MACOSX_DEPLOYMENT_TARGET="$host"
    settings+=("MACOSX_DEPLOYMENT_TARGET=$host")
fi

export PATH="/opt/homebrew/opt/rustup/bin:$HOME/.cargo/bin:$PATH"
if command -v rustup >/dev/null; then
    rustup target add aarch64-apple-darwin
fi

echo "== Engine bridge"
bash scripts/build_bridge.sh
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$HOME/Library/Caches/plain-open-pdf/mac-os-bridge-target}"
(
    cd engine_bridge
    cargo test --locked
    cargo clippy --locked --all-targets -- -D warnings
    cargo fmt --check
)

echo "== Swift format"
swift format lint --strict --recursive PlainOpenPDF PlainOpenPDFTests PlainOpenPDFUITests

echo "== Unit tests"
artifacts="build/ci-artifacts"
# The result bundle goes on the Mac's own disk: Xcode cannot finish writing
# one on a network share.
scratch="$(mktemp -d)"
result="$scratch/ci-tests.xcresult"
mkdir -p "$artifacts"
runner=()
if [[ -n "${MAC_SLOT_SCRIPT:-}" ]]; then
    runner=(bash "$MAC_SLOT_SCRIPT" --label "PlainOpenPDF macOS checks" --)
fi
status=0
${runner[@]+"${runner[@]}"} xcodebuild test -skipPackagePluginValidation \
    -project PlainOpenPDF.xcodeproj -scheme PlainOpenPDF \
    -destination 'platform=macOS,arch=arm64' -only-testing:PlainOpenPDFTests \
    -parallel-testing-enabled NO -resultBundlePath "$result" -quiet "${settings[@]}" || status=$?

# The summary is what the workflow keeps: which macOS and Xcode ran the
# tests, and how they went.
summary="$artifacts/macos-test-summary.txt"
{
    echo "macOS $(sw_vers -productVersion) ($(sw_vers -buildVersion)), $(uname -m)"
    xcodebuild -version | tr '\n' ' '
    echo
    echo "Built for macOS ${MACOSX_DEPLOYMENT_TARGET:-$minimum}; the project's minimum is $minimum."
    counts="$(xcrun xcresulttool get test-results summary --path "$result" --compact 2>/dev/null |
        grep -o -E '"(result|totalTestCount|passedTests|failedTests|skippedTests)":("[A-Za-z]*"|[0-9]+)' |
        sort -u | tr '\n' ' ')"
    echo "${counts:-No test results were written.}"
} >"$summary"
cat "$summary"
rm -rf "$scratch"
exit "$status"
