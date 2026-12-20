#!/usr/bin/env bash
# Builds frame/out/frame.apk with the Android SDK's command-line tools (no Gradle).
#   ANDROID_SDK  SDK folder with platforms;android-23 and build-tools;37.0.0 (default ~/android/sdk)
#   FRAME_CACERTS  PEM bundle of trusted authorities (default /etc/ssl/certs/ca-certificates.crt)
#   JAVA_HOME    JDK 17 or newer (default ~/android/jdk)
#   FRAME_KEYSTORE  signing key, made on first build (default work/frame.keystore). Keep it:
#                   updates to the installed app must be signed with the same key.
set -euo pipefail
cd "$(dirname "$0")"
SDK=${ANDROID_SDK:-$HOME/android/sdk}
JDK=${JAVA_HOME:-$HOME/android/jdk}; export PATH="$JDK/bin:$PATH"
BT=$SDK/build-tools/37.0.0
JAR=$SDK/platforms/android-23/android.jar
KS=${FRAME_KEYSTORE:-../work/frame.keystore}
rm -rf out && mkdir -p out/classes out/dex

"$BT/aapt2" compile --dir res -o out/res.zip
# certificate authorities for Trust.java, from this machine's (Mozilla-derived) store
mkdir -p out/assets && cp "${FRAME_CACERTS:-/etc/ssl/certs/ca-certificates.crt}" out/assets/cacerts.pem
"$BT/aapt2" link -I "$JAR" --manifest AndroidManifest.xml -A out/assets -o out/unsigned.apk out/res.zip
javac -source 8 -target 8 -Xlint:-options -bootclasspath "$JAR" -d out/classes $(find src -name '*.java')
"$BT/d8" --min-api 23 --lib "$JAR" --output out/dex $(find out/classes -name '*.class')
(cd out/dex && zip -qj ../unsigned.apk classes.dex)
"$BT/zipalign" -f 4 out/unsigned.apk out/aligned.apk

if [ ! -f "$KS" ]; then
  mkdir -p "$(dirname "$KS")"
  keytool -genkeypair -keystore "$KS" -storepass frame-key -keypass frame-key -alias frame \
    -keyalg RSA -keysize 3072 -validity 36500 -dname "CN=Birds in Watercolor frame" >/dev/null
fi
"$BT/apksigner" sign --ks "$KS" --ks-pass pass:frame-key --out out/frame.apk out/aligned.apk
echo "built $(pwd)/out/frame.apk"
