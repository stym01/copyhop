#!/usr/bin/env bash
# Builds and signs ../CopyHop.apk. Needs only the JDK and the two packages in ../sdk.
set -euo pipefail
cd "$(dirname "$0")"
[ -n "${JAVA_HOME:-}" ] && export PATH="$JAVA_HOME/bin:$PATH"
command -v keytool >/dev/null || export PATH="$(ls -d "/c/Program Files/Java"/jdk-*/bin 2>/dev/null | tail -1):$PATH"
[ -f ../sdk/r8.jar ] || bash ../scripts/get-sdk.sh
AAPT=$(ls ../sdk/build-tools/*/aapt2* | head -1); BT=$(dirname "$AAPT"); JAR=$(echo ../sdk/platform/*/android.jar)
rm -rf out && mkdir -p out/gen out/classes out/dex out/assets
cp ../pc/ui.html out/assets/
"$AAPT" compile --dir res -o out/res.zip
"$AAPT" link -o out/base.apk -I "$JAR" --manifest AndroidManifest.xml --java out/gen -A out/assets --auto-add-overlay out/res.zip
javac -nowarn -Xlint:-options -encoding UTF-8 -source 11 -target 11 -classpath "$JAR" -d out/classes $(find src out/gen -name '*.java')
java -cp ../sdk/r8.jar com.android.tools.r8.D8 --release --min-api 29 --lib "$JAR" --output out/dex $(find out/classes -name '*.class')
${PYTHON:-python} -c "import zipfile; z=zipfile.ZipFile('out/base.apk','a',zipfile.ZIP_DEFLATED); z.write('out/dex/classes.dex','classes.dex'); z.close()"
"$BT/zipalign" -f -p 4 out/base.apk out/aligned.apk
# The signing key must stay the same, or the phone refuses updates.
if [ ! -f signing.jks ]; then
  head -c 24 /dev/urandom | base64 | tr -d '/+=\n' > signing.pass
  keytool -genkeypair -keystore signing.jks -storepass "$(cat signing.pass)" -alias copyhop -keyalg EC -groupname secp256r1 \
    -validity 20000 -dname "CN=CopyHop" 2>/dev/null
fi
java -jar "$BT/lib/apksigner.jar" sign --ks signing.jks --ks-pass file:signing.pass --out ../CopyHop.apk out/aligned.apk
java -jar "$BT/lib/apksigner.jar" verify --print-certs ../CopyHop.apk | head -2
rm -f ../CopyHop.apk.idsig; ls -la ../CopyHop.apk
