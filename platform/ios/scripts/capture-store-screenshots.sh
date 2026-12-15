#!/usr/bin/env bash
# Captures the App Store screenshots with StoreScreenshotsUITests.
#
# Usage: bash platform/ios/scripts/capture-store-screenshots.sh [option ...] [display ...]
#   display: iphone-6.9, iphone-6.3, iphone-duo, ipad-13, or all (the default)
#   --rebuild          build even when no source file changed
#   --no-build         never build; fail when there is no kept build
#   --serial           one display at a time, booting one Simulator at a time
#   --keep-simulators  keep the temporary Simulators for the next run
#   --own-simulators   use a temporary Simulator for every display
#   --review-only      run only the review test, from a Release build, and
#                      replace only the review/ set
#   --clean            delete the kept build and leftover Simulators, then stop
#
# The app is built once (see store-run-common.sh) and the displays are then
# captured at the same time from that build, each on its own Simulator. A
# rerun with unchanged sources builds nothing. With --serial each Simulator is
# booted just before its own display and put back right after it, so the run
# boots only one at a time: the choice when the Mac is short of memory.
#
# For each display the script looks for an installed Simulator of the right
# device type and uses it as it is: nothing is erased, only this app is
# removed first so it starts with no data. When none is installed, it creates
# a Simulator named "Store Shots <app-slug> <display>" on an iOS version that
# is already installed, and deletes it again when the script ends, even after
# a failure.
# It never downloads an iOS version. The kept Simulators lack the 6.3-inch
# iPhone type, so a run without --keep-simulators creates one and deletes it
# again: a cold boot of about 20 to 25 s, and a burst of crash reports and
# Problem Reporter windows from the shutdown. Pass --keep-simulators on every
# run of a task but the last; the last run, without it, deletes it, or --clean
# does when the task ends after a kept run.
#
# Two runs never share a Simulator: the script takes a lock for each installed
# Simulator it uses (claim_simulator in store-run-common.sh), and uses a
# temporary one of its own when another run holds the lock, a running
# xcodebuild names the Simulator, or it is booted while an xcodebuild or
# another capture or video run is going. --own-simulators does that for every
# display without looking. A second run for the same app stops at once.
#
# While a test runs, each display prints a line a minute with the time so far
# and the test it is in. A test is stopped after test_time_limit seconds (10
# minutes unless store-run-common.sh says otherwise), so a hung run ends.
#
# The iPhone Duo runs only on its own iOS runtime (iOS-27-2-iPhone19-4 on
# 2026-12-03), which `xcodebuild -downloadPlatform iOS` installs. Without it
# the script skips iphone-duo with a note, and fails only when iphone-duo was
# named.
#
# The script sets light appearance and a 9:41 status bar for the run, puts
# both back afterwards, and replaces the PNGs in the output folder set below,
# one subfolder per display. An attachment named review-<screen> is a
# screenshot for App Review, such as the purchase screen each In-App Purchase
# and subscription needs: it goes to the review/ subfolder instead. It
# uploads nothing.
#
# With storekit_file set below, the app's products come from its local
# StoreKit configuration (give_storekit in store-run-common.sh), so a purchase
# screen shows them before App Store Connect serves them: the way to capture
# a new In-App Purchase's review screenshot, which App Store Connect needs
# before the product leaves Missing Metadata. --review-only then runs just
# review_testing, the test that captures the review-<screen> attachments,
# from a Release build, so no Debug-only control shows in the screenshot.
# Without storekit_file the products come from App Store Connect.
set -euo pipefail
# The app's settings and the kept build are in the file beside this one.
source "$(dirname "${BASH_SOURCE[0]}")/store-run-common.sh"

# This script's settings. Check the device types with
# `xcrun simctl list devicetypes` and each size with the plugin's
# check_screenshots.py, because Apple changes both with new devices.
only_testing="$ui_test_target/StoreScreenshotsUITests"
# The test that opens the purchase screen and captures review-<screen>.
review_testing="$ui_test_target/StoreScreenshotsUITests/testCaptureReviewScreenshots"
# The local StoreKit configuration under platform/ios/, or empty for none.
storekit_file=""
# --review-only builds this configuration, so a review screenshot shows what
# the shipped app shows and no Debug-only controls. Switching configuration
# rebuilds the kept build once.
review_configuration="Release"
supports_ipad=yes
# Where the sets go, under platform/ios/. The script replaces the PNGs there.
output_folder="assets/store"
# Files a screenshot opens from Files' On My iPhone folder, which a UI test
# cannot fill: "path under platform/ios/|name in On My iPhone" each. They are
# copied there before each display's test and removed after it; a different
# file of the same name already there stops the display.
sample_files=()

# display|device type|width|height
displays=(
  # PlainOpenPDF is made for iPad only (TARGETED_DEVICE_FAMILY = 2).
  "ipad-13|com.apple.CoreSimulator.SimDeviceType.iPad-Pro-13-inch-M5-12GB|2064|2752"
)

usage() {
  sed -n '4,13p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//' >&2
  exit 2
}

# Prints the Simulator's On My iPhone folder, opening Files once if it does
# not exist yet.
on_my_iphone() {
  local udid="$1" groups plist try
  groups="$HOME/Library/Developer/CoreSimulator/Devices/$udid/data/Containers/Shared/AppGroup"
  for try in 1 2 3 4 5 6 7 8 9 10; do
    plist="$(grep -l group.com.apple.FileProvider.LocalStorage \
      "$groups"/*/.com.apple.mobile_container_manager.metadata.plist 2>/dev/null | head -1 || true)"
    if [[ -n "$plist" && -d "$(dirname "$plist")/File Provider Storage" ]]; then
      xcrun simctl terminate "$udid" com.apple.DocumentsApp 2>/dev/null || true
      echo "$(dirname "$plist")/File Provider Storage"
      return 0
    fi
    if ((try == 1)); then
      xcrun simctl launch "$udid" com.apple.DocumentsApp >/dev/null 2>&1 || true
    fi
    sleep 2
  done
  xcrun simctl terminate "$udid" com.apple.DocumentsApp 2>/dev/null || true
  echo "The On My iPhone folder of $udid was not found." >&2
  return 1
}

# seed_sample_files <udid>: copies each of sample_files into On My iPhone.
seed_sample_files() {
  ((${#sample_files[@]})) || return 0
  local folder entry source name
  folder="$(on_my_iphone "$1")" || return 1
  for entry in "${sample_files[@]}"; do
    source="$ios_dir/${entry%%|*}" name="${entry#*|}"
    if [[ ! -f "$source" ]]; then
      echo "The sample file $source does not exist." >&2
      return 1
    fi
    if [[ -e "$folder/$name" ]] && ! cmp -s "$folder/$name" "$source"; then
      echo "On My iPhone on $1 already has another $name; leaving it alone." >&2
      return 1
    fi
    cp "$source" "$folder/$name"
  done
}

# remove_sample_files <udid>: removes the copies, and only files equal to them.
remove_sample_files() {
  ((${#sample_files[@]})) || return 0
  local folder entry
  folder="$(on_my_iphone "$1")" || return 0
  for entry in "${sample_files[@]}"; do
    if cmp -s "$folder/${entry#*|}" "$ios_dir/${entry%%|*}"; then
      rm -f "$folder/${entry#*|}"
    fi
  done
}

build_mode=auto
serial=no
keep_simulators=no
own_simulators=no
review_only=no
wanted=()
while (($#)); do
  case "$1" in
    --rebuild) build_mode=rebuild ;;
    --no-build) build_mode=no-build ;;
    --serial) serial=yes ;;
    --keep-simulators) keep_simulators=yes ;;
    --own-simulators) own_simulators=yes ;;
    --review-only) review_only=yes ;;
    --clean) clean_store_runs; exit 0 ;;
    -*) usage ;;
    *) wanted+=("$1") ;;
  esac
  shift
done
if ((${#wanted[@]} == 0)); then
  wanted=(all)
fi
if [[ "$review_only" == yes ]]; then
  configuration="$review_configuration"
  if [[ -z "$storekit_file" ]]; then
    echo "NOTE: storekit_file is empty, so the purchase screen shows what App Store" >&2
    echo "  Connect serves: a new In-App Purchase still in Missing Metadata stays a" >&2
    echo "  loading placeholder, and a changed description shows the old one. Set" >&2
    echo "  storekit_file to capture a new or changed product." >&2
  fi
fi

selected=()
for entry in "${displays[@]}"; do
  display="${entry%%|*}"
  if [[ "$display" == ipad-* && "$supports_ipad" != yes ]]; then
    continue
  fi
  for want in "${wanted[@]}"; do
    if [[ "$want" == all || "$want" == "$display" ]]; then
      selected+=("$entry")
      break
    fi
  done
done
if ((${#selected[@]} == 0)); then
  usage
fi

one_run_per_app
# Waits here while the Mac's run slots are taken or another store run is going.
# Giving up (75) or a refusal must not leave this app's lock behind.
take_run_slot store "$app_slug screenshots" || {
  status=$?
  drop_locks
  exit "$status"
}
# Logs, results and what a failed test left stay here until the next run.
work="$runs_dir/screenshot-run"
rm -rf "$work"
mkdir -p "$work"

# Each <display>.simulator file holds "udid temporary was-booted appearance".
deleted=0
# put_back <display>: puts the display's Simulator back the way it was, or
# deletes it when it is temporary and not kept, then forgets it.
put_back() {
  local file="$work/$1.simulator" udid temporary was_booted appearance
  [[ -e "$file" ]] || return 0
  read -r udid temporary was_booted appearance <"$file"
  if [[ "$temporary" == yes && "$keep_simulators" == no ]]; then
    xcrun simctl shutdown "$udid" 2>/dev/null || true
    xcrun simctl delete "$udid" 2>/dev/null || true
    echo "Deleted the temporary Simulator $udid."
    deleted=$((deleted + 1))
  else
    xcrun simctl status_bar "$udid" clear 2>/dev/null || true
    if [[ -n "$appearance" ]]; then
      xcrun simctl ui "$udid" appearance "$appearance" 2>/dev/null || true
    fi
    if [[ "$was_booted" == no ]]; then
      xcrun simctl shutdown "$udid" 2>/dev/null || true
    fi
    if [[ "$temporary" == yes ]]; then
      echo "Kept the temporary Simulator $udid; --clean deletes it."
    fi
  fi
  drop_lock "$udid"
  rm -f "$file"
}

# Puts every Simulator still listed back the way it was and deletes the
# temporary ones.
clean_up() {
  local file
  for file in "$work"/*.simulator; do
    [[ -e "$file" ]] || continue
    file="${file##*/}"
    put_back "${file%.simulator}"
  done
  if ((deleted > 0)); then
    echo "Running again in this task? Pass --keep-simulators so the next run" \
      "does not create these $deleted Simulator(s) again, and leave it off the last run."
  fi
  drop_locks
}
trap clean_up EXIT

# capture <display> <udid> <width> <height>: one display, from the kept build.
capture() {
  local display="$1" udid="$2" width="$3" height="$4" started=$SECONDS
  local results="$work/$display.xcresult" log="$work/$display.log"
  # Start with no data, without erasing the Simulator's other apps.
  xcrun simctl terminate "$udid" "$bundle_id" 2>/dev/null || true
  xcrun simctl uninstall "$udid" "$bundle_id" 2>/dev/null || true
  xcrun simctl ui "$udid" appearance light
  tidy_simulator "$udid"
  if [[ -n "$storekit_file" ]]; then
    give_storekit "$udid" "$storekit_file" "$work/$display-storekit" "$review_testing" \
      TEST_RUNNER_CAPTURE_STORE_SCREENSHOTS=1
    # Giving it may have installed and run the app; start with no data again.
    xcrun simctl terminate "$udid" "$bundle_id" 2>/dev/null || true
    xcrun simctl uninstall "$udid" "$bundle_id" 2>/dev/null || true
  fi
  local test_id="$only_testing"
  [[ "$review_only" == yes ]] && test_id="$review_testing"
  progress_label="$display"

  seed_sample_files "$udid" || return 1
  if ! run_ui_test "$udid" "$test_id" "$results" "$log" \
    TEST_RUNNER_CAPTURE_STORE_SCREENSHOTS=1; then
    remove_sample_files "$udid"
    echo "The test failed for $display." >&2
    report_failure "$results" "$log" "$work/$display-failure"
    return 1
  fi
  remove_sample_files "$udid"

  xcrun xcresulttool export attachments --path "$results" \
    --output-path "$work/$display" >/dev/null
  local out="$ios_dir/$output_folder/$display"
  local review="$ios_dir/$output_folder/review/$display"
  # Attachments named NN-screen are the screenshots and review-screen the
  # App Review ones; the rest are logs.
  python3 -I - "$work/$display" "$out" "$review" "$review_only" >"$work/$display.files" <<'PY'
import glob, json, os, re, shutil, sys
source, out, review, review_only = sys.argv[1:5]
found = []
for test in json.load(open(f"{source}/manifest.json")):
    for item in test["attachments"]:
        match = re.match(r"((\d\d|review)-[a-z0-9-]+)_\d+_", item["suggestedHumanReadableName"])
        if match:
            folder = review if match.group(2) == "review" else out
            found.append((f"{source}/{item['exportedFileName']}", folder, f"{match.group(1)}.png"))
# The old set is replaced only when the run produced a new one; a review-only
# run replaces only the review set, and only when it produced one.
if review_only == "yes":
    found = [item for item in found if item[1] == review]
if found and (review_only == "yes" or any(folder == out for _, folder, _ in found)):
    for folder in {folder for _, folder, _ in found}:
        os.makedirs(folder, exist_ok=True)
        for old in glob.glob(f"{folder}/*.png"):
            os.remove(old)
    for path, folder, name in sorted(found, key=lambda item: (item[1] != out, item[2])):
        shutil.copy(path, f"{folder}/{name}")
        print(f"{folder}/{name}")
PY
  local count=0 file size
  while read -r file; do
    size="$(sips -g pixelWidth -g pixelHeight "$file" | awk '/pixel/ {print $2}' | paste -sd x -)"
    if [[ "$size" != "${width}x${height}" ]]; then
      echo "$file is $size, not ${width}x${height}." >&2
      return 1
    fi
    echo "   ${file#"$ios_dir/$output_folder/"} $size"
    count=$((count + 1))
  done <"$work/$display.files"
  if ((count == 0)); then
    echo "No screenshots were captured for $display; was the test skipped?" >&2
    return 1
  fi
  echo "   $display took $((SECONDS - started)) s"
}

run_started=$SECONDS
ensure_build "$build_mode"

# Find or create each display's Simulator and start them, at most
# simultaneous_boots at a time, then wait for all of them. Three cold boots at
# once overloaded the Mac on 2026-12-02: Calendar in two of the new Simulators
# was killed by its 30-second launch watchdog. A Simulator that is already
# booted does not count, because bootstatus returns at once for it. With
# --serial nothing is booted here: each display boots its own Simulator below.
simultaneous_boots=2
booting=()
skipped=()
# runtime_for <device type>: the newest installed iOS runtime that runs it.
runtime_for() {
  xcrun simctl list runtimes available -j | python3 -I -c '
import json, sys
found = [r for r in json.load(sys.stdin)["runtimes"]
         if any(d["identifier"] == sys.argv[1] for d in r.get("supportedDeviceTypes", []))]
if found:
    print(max(found, key=lambda r: [int(p) for p in r["version"].split(".")])["identifier"])
' "$1"
}
for entry in "${selected[@]}"; do
  IFS='|' read -r display device_type width height <<<"$entry"
  name="Store Shots $app_slug $display"
  found="$(find_simulator "$device_type" "$name" "$own_simulators")"
  if [[ -n "$found" ]]; then
    read -r udid state temporary <<<"$found"
    if [[ "$temporary" == no ]] && ! claim_simulator "$udid" "$state"; then
      echo "== $display: another run may be using the installed Simulator $udid;"         "this run uses one of its own."
      found="$(find_simulator "$device_type" "$name" yes)"
    fi
  fi
  if [[ -n "$found" ]]; then
    read -r udid state temporary <<<"$found"
    echo "== $display: using the Simulator $udid"
  else
    runtime="$(runtime_for "$device_type")"
    if [[ -z "$runtime" ]]; then
      echo "== $display: skipped, no installed iOS runtime runs $device_type." >&2
      echo "   Ask the owner before downloading one (xcodebuild -downloadPlatform iOS)." >&2
      skipped+=("$display")
      continue
    fi
    if ! udid="$(xcrun simctl create "$name" "$device_type" "$runtime" 2>"$work/create.log")"; then
      cat "$work/create.log" >&2
      exit 1
    fi
    state=Shutdown
    temporary=yes
    echo "== $display: created a temporary Simulator $udid"
  fi
  was_booted=no
  [[ "$state" == Booted ]] && was_booted=yes
  echo "$udid $temporary $was_booted" >"$work/$display.simulator"
  if [[ "$serial" == no ]]; then
    if ((${#booting[@]} >= simultaneous_boots)); then
      xcrun simctl bootstatus "${booting[0]}" -b >/dev/null
      booting=("${booting[@]:1}")
    fi
    xcrun simctl boot "$udid" 2>/dev/null || true
    if [[ "$was_booted" == no ]]; then
      booting+=("$udid")
    fi
  fi
done
if ((${#skipped[@]} > 0)); then
  kept=()
  for entry in "${selected[@]}"; do
    [[ -e "$work/${entry%%|*}.simulator" ]] && kept+=("$entry")
  done
  if ((${#kept[@]} == 0)); then
    echo "No display has a Simulator to run on." >&2
    exit 1
  fi
  selected=("${kept[@]}")
fi
if [[ "$serial" == no ]]; then
  for entry in "${selected[@]}"; do
    display="${entry%%|*}"
    read -r udid temporary was_booted <"$work/$display.simulator"
    xcrun simctl bootstatus "$udid" -b >/dev/null
    echo "$udid $temporary $was_booted $(xcrun simctl ui "$udid" appearance)" \
      >"$work/$display.simulator"
  done
  echo "   Simulators ready $((SECONDS - run_started)) s after the start"
fi

# Capture every display at the same time, each writing to its own file, and
# print each display's output when it has finished. With --serial, boot one
# display's Simulator, capture, and put it back before the next one boots.
# The progress lines of a running test go straight to this script's output.
exec 3>&1
progress_fd=3
failed=0
finish() {
  local display="$1" pid="$2" status=0
  wait "$pid" || status=$?
  echo "== $display"
  cat "$work/$display.out"
  if ((status != 0)); then
    failed=$((failed + 1))
  fi
}
if [[ "$serial" == yes ]]; then
  for entry in "${selected[@]}"; do
    IFS='|' read -r display device_type width height <<<"$entry"
    read -r udid temporary was_booted <"$work/$display.simulator"
    booted=$SECONDS
    xcrun simctl boot "$udid" 2>/dev/null || true
    xcrun simctl bootstatus "$udid" -b >/dev/null
    echo "$udid $temporary $was_booted $(xcrun simctl ui "$udid" appearance)" \
      >"$work/$display.simulator"
    echo "   $display: Simulator ready in $((SECONDS - booted)) s"
    (capture "$display" "$udid" "$width" "$height") >"$work/$display.out" 2>&1 &
    finish "$display" $!
    put_back "$display"
  done
else
  pids=()
  for entry in "${selected[@]}"; do
    IFS='|' read -r display device_type width height <<<"$entry"
    read -r udid _ <"$work/$display.simulator"
    (capture "$display" "$udid" "$width" "$height") >"$work/$display.out" 2>&1 &
    pids+=($!)
  done
  index=0
  for entry in "${selected[@]}"; do
    finish "${entry%%|*}" "${pids[$index]}"
    index=$((index + 1))
  done
fi
echo "== Finished in $((SECONDS - run_started)) s"
# A skipped display counts as failed only when it was named.
for display in ${skipped[@]+"${skipped[@]}"}; do
  for want in "${wanted[@]}"; do
    if [[ "$want" == "$display" ]]; then
      echo "$display was skipped." >&2
      failed=$((failed + 1))
    fi
  done
done
if ((failed > 0)); then
  echo "$failed display(s) failed; their old screenshots were left in place." >&2
  exit 1
fi
