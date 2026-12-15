#!/usr/bin/env bash
# Shared by capture-store-screenshots.sh and record-review-video.sh. Sourced,
# not run: it holds this app's settings, the kept build that both scripts
# test from, and the Simulator and StoreKit helpers. Copy the three scripts
# together: each needs the helpers of the same version. A copy without
# claim_simulator is older than 2026-12-06 and does not notice a second run
# on the same Simulator, and one without take_run_slot is older than
# 2026-12-07 and does not wait for a run slot: replace all three, keeping
# the settings.
#
# The sources are first mirrored with rsync to a folder on the Mac's own
# disk, because building from a network share is many times slower. The app
# and its UI tests are then built once from the mirror with
# `xcodebuild build-for-testing`, for any Simulator, and both scripts run
# `test-without-building` from that build, so a rerun compiles nothing. A new
# build is made only when rsync copied a change, and it is incremental.
# --rebuild forces a build and --no-build forbids one. Everything is kept in
# one folder outside the repository; --clean deletes it.

# This app's settings. Fill these in.
project="PlainOpenPDF.xcodeproj"
scheme="PlainOpenPDF"
ui_test_target="PlainOpenPDFUITests"
bundle_id="com.plaintxtoffice.plainopenpdf.ipad"
app_slug="plain-open-pdf-ipad"
configuration="Debug"
# Extra xcodebuild build flags. Every app has the SwiftLint build tool
# plug-in, which needs -skipPackagePluginValidation on the command line.
extra_flags=(-skipPackagePluginValidation)
# Folders under platform/ios/ that the build does not read. They are not
# mirrored, and a change inside them does not cause a rebuild.
not_sources=(assets/store review-video)
# How long one test may run, in seconds. XCTest stops a test that runs longer
# (it counts in whole minutes), and run_ui_test stops an xcodebuild that is
# still going test_start_allowance seconds after that, so a hung run ends by
# itself. Raise test_time_limit for a test that needs longer.
test_time_limit=600
test_start_allowance=180
# While a test runs, run_ui_test prints a line this often, in seconds, to the
# output numbered progress_fd, named after progress_label.
progress_every=60
progress_fd=1
progress_label=""

ios_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# The folder that is mirrored, and the project's path inside it. Set
# source_root to the repository root when the project reads files outside
# platform/ios/, and list what to leave out in not_sources from there.
source_root="$ios_dir"
project_path="$project"
# The kept mirror, build and run results. Xcode's own Derived Data folder, so
# clearing derived data frees it; never a network share.
runs_dir="${STORE_RUNS_DIR:-$HOME/Library/Developer/Xcode/DerivedData/$app_slug-store-runs}"
mirror="$runs_dir/source"
build_dir="$runs_dir/derived-data"
xctestrun=""
# One file per installed Simulator a run has taken, and one per app with a run
# going, each holding the run's process ID, so two runs on this Mac never use
# the same Simulator. Every app's scripts share the folder.
locks_dir="/tmp/store-run-locks"

# >>> run slots (the same text in mac_slot.sh and store-run-common.sh; a test compares the two)
# The Mac runs at most run_slots heavy steps at once: builds, tests, archives
# and store runs (the owner's rule, 2026-12-07: two). A step takes a slot file
# in run_slots_dir and a step with no slot waits in line, oldest first. Only
# one store run (screenshots or a review video) goes at a time. A slot whose
# process has ended is free, so a run that was killed blocks nobody.
run_slots=2
run_slots_dir="${IOS_RUN_SLOTS_DIR:-/tmp/ios-run-slots}"
run_slot_max_wait="${IOS_RUN_SLOT_MAX_WAIT:-3600}"
run_slot_file=""
run_slot_label=""

# process_born <pid>: when the process started, as one word, or "-" where ps
# cannot say. It tells a holder from a later process with the same ID.
process_born() {
  local born
  born="$(ps -o lstart= -p "$1" 2>/dev/null | tr -s ' ' '_' || true)"
  echo "${born:--}"
}

# slot_alive <file>: true while the process that wrote the file still runs.
# A slot, the store file and a place in line all hold "pid time kind born label".
slot_alive() {
  local pid started kind born label
  read -r pid started kind born label <"$1" 2>/dev/null || return 1
  [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null && [[ "$born" == "$(process_born "$pid")" ]]
}

# slots_in_use: one line for each slot that is taken.
slots_in_use() {
  local file pid started kind born label now
  now="$(date +%s)"
  for file in "$run_slots_dir"/slot-*; do
    if [[ -e "$file" ]] && slot_alive "$file"; then
      read -r pid started kind born label <"$file" || true
      echo "${label:-process $pid} (process $pid, $(((now - started) / 60)) min)"
    fi
  done
}

# with_slot_mutex <command ...>: runs the command while no other step reads or
# changes the slots. The mutex is held for a moment only, so one older than a
# minute was left by a step that was killed.
with_slot_mutex() {
  local mutex="$run_slots_dir/mutex" status=0
  until mkdir "$mutex" 2>/dev/null; do
    mkdir -p "$run_slots_dir" # deleted while a step waited
    if [[ -n "$(find "$mutex" -maxdepth 0 -mmin +1 2>/dev/null || true)" ]]; then
      rmdir "$mutex" 2>/dev/null || true
    fi
    sleep 1
  done
  "$@" || status=$?
  rmdir "$mutex" 2>/dev/null || true
  return "$status"
}

# try_run_slot <kind> <place in line>: takes a free slot when nobody older is
# waiting for one. A store run that cannot start yet lets others pass.
try_run_slot() {
  local kind="$1" place="$2" other file store_busy=no n=1
  if [[ -e "$run_slots_dir/store" ]] && slot_alive "$run_slots_dir/store"; then
    store_busy=yes
  fi
  for other in "$run_slots_dir"/line-*; do
    [[ -e "$other" ]] || continue
    if [[ "$other" == "$place" ]]; then
      break
    fi
    if ! slot_alive "$other"; then
      rm -f "$other"
    elif [[ "$other" != *-store || "$store_busy" == no ]]; then
      return 1
    fi
  done
  if [[ "$kind" == store && "$store_busy" == yes ]]; then
    return 1
  fi
  while ((n <= run_slots)); do
    file="$run_slots_dir/slot-$n"
    if [[ ! -e "$file" ]] || ! slot_alive "$file"; then
      echo "$$ $(date +%s) $kind $(process_born $$) $run_slot_label" >"$file"
      run_slot_file="$file"
      if [[ "$kind" == store ]]; then
        cp "$file" "$run_slots_dir/store"
      fi
      return 0
    fi
    n=$((n + 1))
  done
  return 1
}

# take_run_slot <kind> <label>: waits in line for a slot and takes it. kind is
# "run" or "store". Inside a step that holds a slot it does nothing: the
# holder exports IOS_RUN_SLOT, which counts only while it names a slot file
# whose process still runs, so a stale value is ignored. A store run inside a
# plain slot is refused (2), because it would skip the one-store-run rule.
# Returns 75 when no slot came free in run_slot_max_wait seconds.
take_run_slot() {
  local kind="$1" place started=$SECONDS report_at=0 waited held_kind rest
  run_slot_label="$2"
  if [[ -n "${IOS_RUN_SLOT:-}" ]]; then
    if [[ "$IOS_RUN_SLOT" == "$run_slots_dir"/slot-* && -e "$IOS_RUN_SLOT" ]] && slot_alive "$IOS_RUN_SLOT"; then
      read -r rest rest held_kind rest <"$IOS_RUN_SLOT" || true
      if [[ "$kind" != store || "$held_kind" == store ]]; then
        return 0
      fi
      echo "A store run was started inside a step that holds a plain run slot. Start the store" \
        "script by itself, or an older copy with mac_slot.sh --store." >&2
      return 2
    fi
    unset IOS_RUN_SLOT
  fi
  mkdir -p "$run_slots_dir"
  place="$run_slots_dir/line-$(date +%s)-$(printf '%07d' $$)-$kind"
  echo "$$ $(date +%s) $kind $(process_born $$) $run_slot_label" >"$place"
  until with_slot_mutex try_run_slot "$kind" "$place"; do
    if [[ ! -e "$place" ]]; then # the folder was deleted: keep the place in line
      mkdir -p "$run_slots_dir"
      echo "$$ $(date +%s) $kind $(process_born $$) $run_slot_label" >"$place"
    fi
    waited=$((SECONDS - started))
    if ((waited >= run_slot_max_wait)); then
      rm -f "$place"
      echo "No run slot came free in $((waited / 60)) min, so nothing was run. In use:" \
        "$(slots_in_use | tr '\n' ';')" >&2
      return 75
    fi
    if ((waited >= report_at)); then
      echo "   waiting for a run slot ($run_slots at once on this Mac, one store run at a time)," \
        "$waited s so far; in use: $(slots_in_use | tr '\n' ';')" >&2
      report_at=$((waited + 60))
    fi
    sleep 5
  done
  rm -f "$place"
  export IOS_RUN_SLOT="$run_slot_file"
  if ((SECONDS - started >= 5)); then
    echo "   got a run slot after $((SECONDS - started)) s" >&2
  fi
}

# drop_run_slot: gives the slot back. It is also free once this process ends.
drop_run_slot() {
  local file pid rest
  for file in "$run_slot_file" "$run_slots_dir/store"; do
    if [[ -n "$file" && -e "$file" ]]; then
      read -r pid rest <"$file" || true
      if [[ "$pid" == "$$" ]]; then
        rm -f "$file"
      fi
    fi
  done
  run_slot_file=""
  unset IOS_RUN_SLOT
}
# <<< run slots

# take_lock <name>: marks <name> as taken by this run. Fails when a run that
# is still going holds it; a lock whose run has ended is taken over.
take_lock() {
  local file="$locks_dir/$1.lock" holder attempt
  mkdir -p "$locks_dir"
  for attempt in 1 2; do
    if (set -o noclobber && echo $$ >"$file") 2>/dev/null; then
      return 0
    fi
    holder="$(cat "$file" 2>/dev/null || true)"
    if [[ "$holder" == "$$" ]]; then
      return 0
    fi
    if [[ "$holder" =~ ^[0-9]+$ ]] && kill -0 "$holder" 2>/dev/null; then
      return 1
    fi
    rm -f "$file"
  done
  return 1
}

# drop_lock <name>: gives up a lock this run holds. drop_locks gives up all,
# and the run slot with them.
drop_lock() {
  local file="$locks_dir/$1.lock"
  if [[ "$(cat "$file" 2>/dev/null || true)" == "$$" ]]; then
    rm -f "$file"
  fi
}
drop_locks() {
  local file
  for file in "$locks_dir"/*.lock; do
    [[ -e "$file" ]] || continue
    file="${file##*/}"
    drop_lock "${file%.lock}"
  done
  drop_run_slot
}

# Stops when another run of these scripts for this app is going: both would
# use the same kept build, run folder and temporary Simulators.
one_run_per_app() {
  if ! take_lock "app-$app_slug"; then
    echo "Another store run for $app_slug is going (process" \
      "$(cat "$locks_dir/app-$app_slug.lock" 2>/dev/null)); wait for it to end." >&2
    exit 1
  fi
}

# other_runs: prints the xcodebuild processes and the other runs of these
# scripts on this Mac, one per line. pgrep leaves out this run's own shells.
other_runs() {
  local list line
  list="$(pgrep -lf "xcodebuil[d]|capture-store-screenshot[s]|record-review-vide[o]" 2>/dev/null || true)"
  while read -r line; do
    [[ -z "$line" || "${line%% *}" == "$$" ]] || echo "$line"
  done <<<"$list"
}

# claim_simulator <udid> <state>: takes an installed Simulator for this run,
# or fails when another run may be using it: one holds its lock, a running
# xcodebuild names it, or it is not shut down while an xcodebuild or another
# run of these scripts is going (as "Keep the simulators few" in
# ios-build-run-debug defines in use). The caller then uses its own Simulator.
claim_simulator() {
  local udid="$1" state="$2" running
  running="$(other_runs)"
  if [[ "$running" == *"$udid"* || ("$state" != Shutdown && -n "$running") ]]; then
    return 1
  fi
  take_lock "$udid"
}

# Copies changed sources to the mirror and prints what changed, if anything.
mirror_sources() {
  local skip=() name
  for name in ${not_sources[@]+"${not_sources[@]}"}; do
    skip+=(--exclude "/$name")
  done
  mkdir -p "$mirror"
  rsync -a --delete --itemize-changes ${skip[@]+"${skip[@]}"} \
    --exclude .git --exclude xcuserdata --exclude .DS_Store --exclude '._*' \
    --exclude '*.xcresult' --exclude /build --exclude .build --exclude DerivedData \
    "$source_root/" "$mirror/"
}

# Prints the test run file of the kept build, if there is one.
kept_xctestrun() {
  local file newest=""
  for file in "$build_dir"/Build/Products/*.xctestrun; do
    [[ -e "$file" ]] || continue
    [[ -z "$newest" || "$file" -nt "$newest" ]] && newest="$file"
  done
  echo "$newest"
}

# ensure_build [auto|rebuild|no-build]: sets $xctestrun, building when needed.
ensure_build() {
  local mode="${1:-auto}" changes settings stored="" log="$runs_dir/build.log" started
  mkdir -p "$runs_dir"
  xctestrun="$(kept_xctestrun)"
  if [[ "$mode" == no-build ]]; then
    if [[ -z "$xctestrun" ]]; then
      echo "There is no kept build in $runs_dir; run once without --no-build." >&2
      exit 1
    fi
    echo "== Using the kept build as it is"
    return
  fi
  started=$SECONDS
  changes="$(mirror_sources)"
  echo "== Sources mirrored to this Mac in $((SECONDS - started)) s"
  # build-for-testing builds every test target in the scheme, so a Release
  # build also compiles the unit tests, whose @testable imports need
  # testability, which Release turns off. Turning it on changes no #if DEBUG
  # code, so the app still looks as it ships.
  local build_flags=(${extra_flags[@]+"${extra_flags[@]}"})
  if [[ "$configuration" == Release ]]; then
    build_flags+=(ENABLE_TESTABILITY=YES)
  fi
  # A change of configuration, flags or Xcode needs a new build too.
  settings="$configuration ${build_flags[*]-}$(xcodebuild -version | tr '\n' ' ')"
  if [[ -f "$runs_dir/build-settings" ]]; then
    stored="$(<"$runs_dir/build-settings")"
  fi
  if [[ "$mode" != rebuild && -n "$xctestrun" && -z "$changes" && "$settings" == "$stored" ]]; then
    echo "== Sources unchanged: using the kept build"
    return
  fi
  echo "== Building"
  rm -f "$runs_dir/build-settings" "$build_dir"/Build/Products/*.xctestrun
  started=$SECONDS
  # A generic destination builds for any Simulator, iPhone or iPad. ARCHS keeps
  # it to this Mac's own architecture, as a build for one Simulator would be.
  if ! xcodebuild build-for-testing -project "$mirror/$project_path" -scheme "$scheme" \
    -configuration "$configuration" -destination "generic/platform=iOS Simulator" \
    -derivedDataPath "$build_dir" ARCHS="$(uname -m)" \
    ${build_flags[@]+"${build_flags[@]}"} >"$log" 2>&1; then
    grep -E "error:|\*\* " "$log" | tail -n 20 | sed "s|$mirror/|$source_root/|g" >&2
    echo "The build failed; the log is $log." >&2
    exit 1
  fi
  xctestrun="$(kept_xctestrun)"
  if [[ -z "$xctestrun" ]]; then
    echo "The build made no .xctestrun file in $build_dir/Build/Products." >&2
    exit 1
  fi
  echo "$settings" >"$runs_dir/build-settings"
  echo "   built in $((SECONDS - started)) s"
}

# Prints the path of the built app, found by its bundle ID.
built_app() {
  local app
  for app in "$build_dir"/Build/Products/*-iphonesimulator/*.app; do
    [[ -e "$app/Info.plist" ]] || continue
    if [[ "$(plutil -extract CFBundleIdentifier raw "$app/Info.plist" 2>/dev/null)" == \
      "$bundle_id" ]]; then
      echo "$app"
      return
    fi
  done
}

# find_simulator <device type> <temporary name> <own: yes|no>
# Prints "udid state temporary" for the Simulator to use, or nothing. With own
# "no" an installed Simulator of the device type wins; a Simulator a script
# left behind is found by its name and counts as temporary. Temporary names
# hold the app's slug, so two apps' runs never share a temporary Simulator.
find_simulator() {
  xcrun simctl list devices available -j | python3 -I -c '
import json, sys
device_type, temporary_name, own = sys.argv[1:4]
found = None
for devices in json.load(sys.stdin)["devices"].values():
    for device in devices:
        name = device["name"]
        if name == temporary_name:
            found = found or (device, "yes")
        elif (own == "no" and device.get("deviceTypeIdentifier") == device_type
              and not name.startswith(("Store Shots", "Review Video"))):
            found = (device, "no")
if found:
    # One word per field: the scripts split this line on spaces ("Shutting Down").
    print(found[0]["udid"], found[0]["state"].replace(" ", ""), found[1])
' "$1" "$2" "$3"
}

# Gives a booted Simulator a clean, fixed status bar and no keyboard tips.
# iOS 27.2 keeps "the swipe-typing tip was shown" (Speed up your typing by
# sliding your finger across the letters) as DidShowContinuousPathIntroduction
# in com.apple.keyboard.preferences; earlier versions used
# com.apple.Preferences. Both are written, before the app first opens a
# keyboard.
tidy_simulator() {
  local udid="$1" key domain
  xcrun simctl status_bar "$udid" override --time 9:41 \
    --dataNetwork wifi --wifiMode active --wifiBars 3 \
    --cellularMode active --cellularBars 4 \
    --batteryState charged --batteryLevel 100
  for domain in com.apple.keyboard.preferences com.apple.Preferences; do
    for key in DidShowContinuousPathIntroduction KeyboardDidShowProductivityTutorial \
      DidShowGestureKeyboardIntroduction; do
      xcrun simctl spawn "$udid" defaults write "$domain" "$key" -bool true
    done
  done
}

# storekit_folder <udid> <seconds>: prints the Simulator's StoreKit folder,
# waiting up to <seconds> for it to appear, or nothing.
storekit_folder() {
  local udid="$1" left="$2" metadata
  local groups="$HOME/Library/Developer/CoreSimulator/Devices/$udid/data/Containers/Shared/AppGroup"
  while :; do
    for metadata in "$groups"/*/.com.apple.mobile_container_manager.metadata.plist; do
      [[ -e "$metadata" ]] || continue
      if [[ "$(plutil -extract MCMMetadataIdentifier raw "$metadata" 2>/dev/null)" == \
        "group.com.apple.storekit" ]]; then
        dirname "$metadata"
        return 0
      fi
    done
    ((left > 0)) || return 0
    left=$((left - 1))
    sleep 1
  done
}

# give_storekit <udid> <storekit file> <log folder> <warm-up test> [NAME=value ...]
# Gives a booted Simulator the app's local StoreKit configuration (a file
# under platform/ios/), so the app's products come from Xcode's test store:
# they show at once, with the file's names and prices, even for a product App
# Store Connect does not serve yet, and a purchase needs no account.
# Xcode does this by copying the configuration into the Simulator when it
# runs the app; a UI test launches the app itself, so this makes the same
# copy, into the Simulator's StoreKit folder for the app's bundle ID. That
# layout is Xcode's, not a documented one: if a new Xcode moves it, the
# products come from App Store Connect again.
# The Simulator makes its StoreKit folder the first time an app asks the
# store for something. The app is launched once for that; an app that asks
# only on a later screen gets one run of <warm-up test>, with the NAME=value
# settings, which must open that screen (its result does not matter). The
# folder stays when the app is removed, so later runs on a kept Simulator
# find it at once.
give_storekit() {
  local udid="$1" file="$2" logs="$3" warmup="$4" app store
  shift 4
  if [[ ! -f "$ios_dir/$file" ]]; then
    echo "The StoreKit configuration $ios_dir/$file does not exist." >&2
    return 1
  fi
  store="$(storekit_folder "$udid" 0)"
  if [[ -z "$store" ]]; then
    app="$(built_app)"
    if [[ -z "$app" ]]; then
      echo "No built app with the bundle ID $bundle_id in $build_dir." >&2
      return 1
    fi
    xcrun simctl install "$udid" "$app"
    xcrun simctl launch "$udid" "$bundle_id" >/dev/null
    store="$(storekit_folder "$udid" 15)"
    xcrun simctl terminate "$udid" "$bundle_id" 2>/dev/null || true
  fi
  if [[ -z "$store" && -n "$warmup" ]]; then
    echo "   the app did not ask the store at launch; running $warmup once"
    mkdir -p "$logs"
    run_ui_test "$udid" "$warmup" "$logs/storekit-warmup.xcresult" \
      "$logs/storekit-warmup.log" "$@" || true
    store="$(storekit_folder "$udid" 5)"
  fi
  if [[ -z "$store" ]]; then
    echo "The Simulator has no StoreKit folder: the app did not ask the store" >&2
    echo "for anything, or Xcode keeps the folder somewhere new." >&2
    return 1
  fi
  mkdir -p "$store/Documents/Persistence/Octane/$bundle_id"
  cp "$ios_dir/$file" "$store/Documents/Persistence/Octane/$bundle_id/Configuration.storekit"
  echo "   gave the Simulator $file"
}

# forget_storekit <udid>: removes the StoreKit configuration an earlier run
# gave a Simulator for this app, so the app asks App Store Connect again. It
# stays when the app is removed: on 2026-12-06 the kept large iPhone still held
# configurations for four bundle IDs. A purchase made with it is not removed:
# Xcode's test store keeps purchases in the Simulator's own StoreKit database
# (Library/Caches/storeUser.db), which only an erase is known to clear.
forget_storekit() {
  local store
  store="$(storekit_folder "$1" 0)"
  if [[ -n "$store" && -d "$store/Documents/Persistence/Octane/$bundle_id" ]]; then
    rm -rf "$store/Documents/Persistence/Octane/$bundle_id"
    echo "   removed the StoreKit configuration an earlier run left for $bundle_id"
  fi
  return 0
}

# run_ui_test <udid> <test identifier> <result bundle> <log> [NAME=value ...]
# Runs one test from the kept build. Each NAME=value is set for xcodebuild; a
# name that starts with TEST_RUNNER_ reaches the test without that prefix.
# A test is stopped after test_time_limit seconds and xcodebuild itself
# test_start_allowance seconds later; a line every progress_every seconds says
# how long the run has taken and which test is running.
run_ui_test() {
  local udid="$1" test_id="$2" results="$3" log="$4"
  local pid status=0 started=$SECONDS told=$SECONDS now
  shift 4
  rm -rf "$results"
  # Parallel testing would run the test on a clone of the Simulator, which
  # has neither the status bar override nor the app's data.
  env "$@" xcodebuild test-without-building -xctestrun "$xctestrun" \
    -destination "id=$udid" -only-testing:"$test_id" \
    -parallel-testing-enabled NO -test-timeouts-enabled YES \
    -default-test-execution-time-allowance "$test_time_limit" \
    -maximum-test-execution-time-allowance "$test_time_limit" \
    -resultBundlePath "$results" >"$log" 2>&1 &
  pid=$!
  while kill -0 "$pid" 2>/dev/null; do
    sleep 1
    now=$((SECONDS - started))
    if ((now >= test_time_limit + test_start_allowance)); then
      # In one group, so the shell's own "Terminated" line is not printed.
      {
        kill "$pid"
        sleep 5
        kill -9 "$pid"
        wait "$pid"
      } 2>/dev/null || true
      # Written once xcodebuild has ended, or its own output would cover it.
      echo "error: xcodebuild was still going after $now s and was stopped" \
        "(test_time_limit $test_time_limit s, test_start_allowance $test_start_allowance s)." >>"$log"
      return 1
    fi
    if ((SECONDS - told >= progress_every)); then
      told=$SECONDS
      echo "   ${progress_label:-$udid}: $now s so far, $(running_test "$log")" \
        "(a test is stopped after $test_time_limit s)" >&"$progress_fd"
    fi
  done
  wait "$pid" 2>/dev/null || status=$?
  return "$status"
}

# running_test <log>: the test xcodebuild started last, or that none has.
running_test() {
  local name
  name="$(sed -n "s/^Test Case '-\[[^ ]* \(.*\)\]' started.*/\1/p" "$1" 2>/dev/null | tail -n 1)"
  if [[ -n "$name" ]]; then
    echo "in $name"
  else
    echo "no test started yet"
  fi
}

# report_failure <result bundle> <log> <folder>
# Prints the failed assertions and saves what Xcode kept that shows why: the
# interface tree at the failure (every element with its type, identifier and
# label), the query that failed and a recording of the screen during the
# test. A screenshot taken now would show the home screen: the app is closed.
report_failure() {
  local results="$1" log="$2" folder="$3"
  grep -E "error:|\*\* TEST|Testing failed|exceeded execution time allowance" "$log" |
    tail -n 20 |
    sed "s|$mirror/|$source_root/|g" >&2 || true
  rm -rf "$folder"
  mkdir -p "$folder"
  if xcrun xcresulttool export attachments --path "$results" \
    --output-path "$folder/all" >/dev/null 2>&1; then
    python3 -I - "$folder" <<'PY' || true
import json, shutil, sys
folder = sys.argv[1]
kinds = {"App UI hierarchy": "interface-tree.txt", "Debug description": "failed-query.txt",
         "Screen Recording": "screen-recording.mp4"}
newest = {}
for test in json.load(open(f"{folder}/all/manifest.json")):
    for item in test["attachments"]:
        for kind in kinds:
            if item["suggestedHumanReadableName"].startswith(kind):
                if kind not in newest or item["timestamp"] > newest[kind]["timestamp"]:
                    newest[kind] = item
for kind, item in newest.items():
    shutil.copy(f"{folder}/all/{item['exportedFileName']}", f"{folder}/{kinds[kind]}")
PY
    rm -rf "$folder/all"
  fi
  echo "The log is $log. What the failure left is in $folder:" >&2
  ls "$folder" | sed 's/^/   /' >&2
}

# Deletes the kept mirror and build and every Simulator the two scripts left
# behind for this app. Another app's are named after that app and stay.
clean_store_runs() {
  local udid
  one_run_per_app
  xcrun simctl list devices -j | python3 -I -c '
import json, sys
names = (f"Store Shots {sys.argv[1]} ", f"Review Video {sys.argv[1]} ")
for devices in json.load(sys.stdin)["devices"].values():
    for device in devices:
        if device["name"].startswith(names):
            print(device["udid"])
' "$app_slug" | while read -r udid; do
    xcrun simctl shutdown "$udid" 2>/dev/null || true
    xcrun simctl delete "$udid"
    echo "Deleted the Simulator $udid."
  done
  rm -rf "$runs_dir"
  echo "Deleted the kept build $runs_dir."
  drop_locks
}
