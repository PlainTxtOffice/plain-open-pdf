#!/usr/bin/env bash
# Records the App Review walkthrough in the Simulator with
# AppReviewWalkthroughUITests. The last take (without --keep-simulator) is the
# recording sent to App Review; a device recording is made only on request.
#
# Usage: bash platform/ios/scripts/record-review-video.sh [option ...]
#   --rebuild         build even when no source file changed
#   --no-build        never build; fail when there is no kept build
#   --keep-simulator  keep the take's own Simulator for the next take
#   --own-simulator   use a Simulator of the take's own, not the installed one
#   --clean           delete the kept build and leftover Simulators, then stop
#
# The test runs from the same kept build as capture-store-screenshots.sh (see
# store-run-common.sh), so a take after the screenshots, or a second take,
# builds nothing.
#
# Without storekit_file the take buys nothing, so it runs on the installed
# Simulator of device_type, as the owner's simulator rule asks: the script
# removes only this app from it first, with its data, the defaults a session
# wrote for it and any StoreKit configuration an earlier run left, and at the
# end removes the app again and puts back the Simulator's appearance, status
# bar and power state. When another run may be using that Simulator
# (claim_simulator in store-run-common.sh: a run holds its lock, a running
# xcodebuild names it, or it is booted while an xcodebuild or another capture
# or video run is going), or with --own-simulator, the take uses a Simulator
# of its own. A second run for the same app stops at once.
#
# With storekit_file set, the take always uses a Simulator of its own:
# Xcode's test store keeps a purchase in the Simulator's own StoreKit database
# (storeUser.db), not in the app, so only an erase takes it away, and an
# installed Simulator would start the next take, and the screenshot runs, with
# the product already bought (checked on 2026-12-06).
#
# The take's own Simulator is named "Review Video <app-slug> <device>",
# created on an iOS version that is already installed and erased before each
# later take, so the app starts with no data and nothing bought. It is deleted
# when the script ends unless --keep-simulator is given; pass that while
# rehearsing and leave it off for the last take.
#
# A purchase in the video goes through Xcode's local StoreKit test store when
# storekit_file is set below: its payment sheet says "Xcode" and "For testing
# purposes only", the test can confirm it itself, and nothing is charged.
# give_storekit in store-run-common.sh copies the configuration into the
# Simulator the way Xcode does when it runs the app. That layout is Xcode's,
# not a documented one: if a new Xcode moves it, the purchase sheet is the
# App Store's sign-in instead.
# Without storekit_file the Simulator shows the products App Store Connect
# serves, with their real prices, but a purchase asks for a sandbox account.
#
# The script replaces platform/ios/review-video/<video name>, removes the
# folder's other .mp4 files (earlier takes and trimmed copies), and saves every
# attachment named review-<screen> to assets/store/review/. It uploads nothing.
# Frame sheets and trims belong in the run folder it prints at the end.
set -euo pipefail
# The app's settings and the kept build are in the file beside this one.
source "$(dirname "${BASH_SOURCE[0]}")/store-run-common.sh"

# This script's settings.
only_testing="$ui_test_target/AppReviewWalkthroughUITests/testSimulatorWalkthrough"
# The local StoreKit configuration under platform/ios/, or empty for none.
storekit_file=""
video_name="$app_slug-review.mp4"
device_name="iPad"
device_type="com.apple.CoreSimulator.SimDeviceType.iPad-Pro-13-inch-M5-12GB"
# Where the review-<screen> attachments go, under platform/ios/.
review_folder="assets/store/review"

usage() {
  sed -n '6,11p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2
  exit 2
}

build_mode=auto
keep_simulator=no
own_simulator=no
while (($#)); do
  case "$1" in
    --rebuild) build_mode=rebuild ;;
    --no-build) build_mode=no-build ;;
    --keep-simulator) keep_simulator=yes ;;
    --own-simulator) own_simulator=yes ;;
    --clean) clean_store_runs; exit 0 ;;
    *) usage ;;
  esac
  shift
done
# A take that buys from the test store needs a Simulator nothing was bought
# on, which only the take's own, erased Simulator is.
if [[ -n "$storekit_file" ]]; then
  own_simulator=yes
fi

one_run_per_app
# Waits here while the Mac's run slots are taken or another store run is going.
# Giving up (75) or a refusal must not leave this app's lock behind.
take_run_slot store "$app_slug review video" || {
  status=$?
  drop_locks
  exit "$status"
}
# Logs, results and what a failed take left stay here until the next run.
work="$runs_dir/video-run"
rm -rf "$work"
mkdir -p "$work"
name="Review Video $app_slug $device_name"
udid=""
state=""
temporary=""
was_booted=no
appearance=""
recorder=""

# Stops the recording, which also finishes the video file.
stop_recording() {
  if [[ -n "$recorder" ]] && kill -0 "$recorder" 2>/dev/null; then
    kill -INT "$recorder"
    wait "$recorder" 2>/dev/null || true
  fi
  recorder=""
}

# Deletes the take's own Simulator, or keeps it with --keep-simulator, and
# puts an installed one back the way it was, without the app.
clean_up() {
  stop_recording
  drop_locks
  [[ -n "$udid" ]] || return 0
  if [[ "$temporary" == yes ]]; then
    xcrun simctl shutdown "$udid" 2>/dev/null || true
    if [[ "$keep_simulator" == yes ]]; then
      echo "Kept the Simulator $name ($udid); --clean deletes it."
    else
      xcrun simctl delete "$udid" 2>/dev/null || true
      echo "Deleted the Simulator $name ($udid)."
    fi
    return 0
  fi
  xcrun simctl terminate "$udid" "$bundle_id" 2>/dev/null || true
  xcrun simctl uninstall "$udid" "$bundle_id" 2>/dev/null || true
  xcrun simctl status_bar "$udid" clear 2>/dev/null || true
  if [[ -n "$appearance" ]]; then
    xcrun simctl ui "$udid" appearance "$appearance" 2>/dev/null || true
  fi
  if [[ "$was_booted" == no ]]; then
    xcrun simctl shutdown "$udid" 2>/dev/null || true
  fi
  echo "Put the Simulator $udid back as it was, without the app."
}
trap clean_up EXIT

# pick_simulator <own: yes|no>: sets udid, state, temporary and was_booted for
# the Simulator find_simulator chooses, or clears them when there is none.
pick_simulator() {
  local found
  udid="" state="" temporary="" was_booted=no
  found="$(find_simulator "$device_type" "$name" "$1")"
  if [[ -n "$found" ]]; then
    read -r udid state temporary <<<"$found"
    if [[ "$state" == Booted ]]; then
      was_booted=yes
    fi
  fi
  return 0
}

run_started=$SECONDS
ensure_build "$build_mode"

pick_simulator "$own_simulator"
if [[ "$temporary" == no ]] && ! claim_simulator "$udid" "$state"; then
  echo "== Another run may be using $udid; the take uses a Simulator of its own."
  pick_simulator yes
fi
if [[ -z "$udid" ]]; then
  if ! udid="$(xcrun simctl create "$name" "$device_type" 2>"$work/create.log")"; then
    udid=""
    cat "$work/create.log" >&2
    exit 1
  fi
  temporary=yes
  echo "== Created the Simulator $name ($udid)"
elif [[ "$temporary" == yes ]]; then
  # Left by an earlier take: erasing it also takes away what that take bought.
  xcrun simctl shutdown "$udid" 2>/dev/null || true
  xcrun simctl erase "$udid"
  was_booted=no
  echo "== Erased the Simulator $name ($udid)"
else
  echo "== Using the installed Simulator $udid"
fi
xcrun simctl boot "$udid" 2>/dev/null || true
xcrun simctl bootstatus "$udid" -b >/dev/null
appearance="$(xcrun simctl ui "$udid" appearance)"
xcrun simctl ui "$udid" appearance light
tidy_simulator "$udid"
if [[ "$temporary" == no ]]; then
  # Start with no app and no data, without erasing the Simulator's other apps.
  # A flag written with `simctl spawn ... defaults write` outlives the app.
  xcrun simctl terminate "$udid" "$bundle_id" 2>/dev/null || true
  xcrun simctl uninstall "$udid" "$bundle_id" 2>/dev/null || true
  xcrun simctl spawn "$udid" defaults delete "$bundle_id" 2>/dev/null || true
  forget_storekit "$udid"
fi

if [[ -n "$storekit_file" ]]; then
  echo "== Giving the Simulator the StoreKit configuration"
  give_storekit "$udid" "$storekit_file" "$work" "$only_testing" \
    TEST_RUNNER_RECORD_REVIEW_VIDEO=1
  # The take starts with the app not installed and no data.
  xcrun simctl uninstall "$udid" "$bundle_id" 2>/dev/null || true
fi

echo "== Recording"
xcrun simctl io "$udid" recordVideo --codec h264 --force "$work/$video_name" \
  >"$work/record.log" 2>&1 &
recorder=$!
sleep 3
test_started=$SECONDS
progress_label="the take"
if ! run_ui_test "$udid" "$only_testing" "$work/run.xcresult" "$work/test.log" \
  TEST_RUNNER_RECORD_REVIEW_VIDEO=1; then
  stop_recording
  echo "The walkthrough failed; the video up to the failure is $work/$video_name." >&2
  report_failure "$work/run.xcresult" "$work/test.log" "$work/failure"
  exit 1
fi
stop_recording
if grep -q "Executed .* with 1 test skipped" "$work/test.log"; then
  echo "The walkthrough was skipped; nothing was recorded." >&2
  exit 1
fi
echo "   the walkthrough took $((SECONDS - test_started)) s"

out="$ios_dir/review-video"
mkdir -p "$out"
# A successful take replaces every earlier video of this app (the owner's
# rule, 2026-12-05), so review-video/ holds only the new one.
find "$out" -maxdepth 1 -type f -name '*.mp4' ! -name "$video_name" -print -delete |
  sed 's/^/   removed /'
cp -f "$work/$video_name" "$out/$video_name"
echo "   $out/$video_name ($(du -h "$out/$video_name" | cut -f 1))"

# The App Review screenshots, flattened because App Store Connect refuses
# transparency.
xcrun xcresulttool export attachments --path "$work/run.xcresult" \
  --output-path "$work/attachments" >/dev/null
python3 -I - "$work/attachments" >"$work/review-files" <<'PY'
import json, re, sys
source = sys.argv[1]
for test in json.load(open(f"{source}/manifest.json")):
    for item in test["attachments"]:
        match = re.match(r"(review-[a-z0-9-]+)_\d+_", item["suggestedHumanReadableName"])
        if match:
            print(f"{source}/{item['exportedFileName']}", match.group(1))
PY
while read -r file screen; do
  mkdir -p "$ios_dir/$review_folder"
  sips -s format jpeg -s formatOptions best "$file" --out "$work/$screen.jpg" >/dev/null
  sips -s format png "$work/$screen.jpg" --out "$ios_dir/$review_folder/$screen.png" >/dev/null
  echo "   $ios_dir/$review_folder/$screen.png"
done <"$work/review-files"
echo "   run folder for frame sheets and trims: $work"
echo "== Finished in $((SECONDS - run_started)) s"
