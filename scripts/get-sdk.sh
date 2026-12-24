#!/usr/bin/env bash
# Fetches the Android build packages from Google into ./sdk and checks each one.
# By running this you accept Google's Android SDK terms: https://developer.android.com/studio/terms
set -euo pipefail
mkdir -p "$(dirname "$0")/../sdk"; cd "$(dirname "$0")/../sdk"
get() { # url sha1 folder
  curl -sSfL -o part.$3 "$1"; echo "$2  part.$3" | sha1sum -c - >/dev/null; rm -rf "$3"; mkdir "$3"; unzip -q "part.$3" -d "$3"; rm "part.$3"; echo "got $3"; }
R=https://dl.google.com/android/repository
case "$(uname -s)" in
  Linux) BT="build-tools_r34-linux.zip d6d58e0c6925a9e4d9a541e84cd1f405c2f9d2a9";;
  Darwin) BT="build-tools_r34-macosx.zip 00e1301387028f33753e38274401694e1a27c62f";;
  *) BT="build-tools_r34-windows.zip 62cfde1b6fcc3ad12a4d2ba1b537e752768bfd47";;
esac
set -- $BT
get "$R/platform-34-ext7_r03.zip" 1f2e9478d6a7601425ceaa553311dc43191f103d platform & a=$!
get "$R/$1" "$2" build-tools & b=$!
wait $a; wait $b
M=https://dl.google.com/android/maven2/com/android/tools/r8/8.7.18/r8-8.7.18.jar
curl -sSfL -o r8.part "$M"; [ "$(sha1sum < r8.part | cut -c1-40)" = "$(curl -sSfL "$M.sha1" | cut -c1-40)" ]; mv r8.part r8.jar; echo "got r8"
