#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
sdk=${ANDROID_HOME:-"$HOME/Android/Sdk"}
bt="$sdk/build-tools/${BUILD_TOOLS:-36.0.0}"
jar="$sdk/platforms/${PLATFORM:-android-37.0}/android.jar"
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
mkdir -p "$out/classes" build
javac --release 11 -cp "$jar" -d "$out/classes" Probe.java
"$bt/aapt2" link -I "$jar" --manifest AndroidManifest.xml -o "$out/base.apk"
"$bt/d8" --min-api 29 --lib "$jar" --output "$out" "$out"/classes/org/itek/rawprobe/*.class
(cd "$out" && zip -q base.apk classes.dex)
"$bt/zipalign" -f 4 "$out/base.apk" "$out/aligned.apk"
key="${XDG_STATE_HOME:-$HOME/.local/state}/itek/probe-debug.jks"
mkdir -p "$(dirname "$key")"
if [[ ! -e "$key" ]]; then
    (umask 077; keytool -genkeypair -keystore "$key" -storepass android -keypass android \
       -alias probe -keyalg RSA -keysize 2048 -validity 3650 -dname CN=LocalDebug)
fi
"$bt/apksigner" sign --ks "$key" --ks-pass pass:android --out build/probe.apk "$out/aligned.apk"
"$bt/apksigner" verify build/probe.apk
