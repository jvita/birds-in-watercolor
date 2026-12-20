#!/usr/bin/env bash
# Installs the frame on the phone attached over adb, copies the site onto it, and locks it down.
#   ./install.sh          install or update the app and the site, then lock (first time only)
#   ./install.sh --no-lock   install without making the app the device owner
#   ./install.sh --unlock    give the phone back: show every app, drop the kiosk, remove ownership
set -euo pipefail
cd "$(dirname "$0")"
ADB=${ADB:-$HOME/android/platform-tools/adb}
PKG=org.birdsinwatercolor.frame
DEST=/sdcard/Android/data/$PKG/files/site

if [ "${1:-}" = --unlock ]; then
  "$ADB" shell am broadcast -a $PKG.UNLOCK >/dev/null && echo "unlocked"; exit
fi
[ -f out/frame.apk ] || ./build.sh
"$ADB" install -r out/frame.apk
"$ADB" shell mkdir -p $DEST
"$ADB" push --sync ../site/. $DEST/
# remove files that are no longer part of the site
comm -13 <(cd ../site && find . -type f | sed 's|^\./||' | sort) \
         <("$ADB" shell "cd $DEST && find . -type f" | tr -d '\r' | sed 's|^\./||' | sort) |
  while read -r f; do "$ADB" shell rm "$DEST/$f" </dev/null; echo "removed $f"; done
if [ "${1:-}" != --no-lock ] && ! "$ADB" shell dumpsys device_policy | grep -q "$PKG"; then
  # works only while no accounts are signed in on the phone
  "$ADB" shell dpm set-device-owner $PKG/.Admin
fi
"$ADB" shell am start -n $PKG/.MainActivity >/dev/null
echo "done"
