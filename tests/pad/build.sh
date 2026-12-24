#!/usr/bin/env bash
# Builds the little test-only text field app. Run android/build.sh first (it fetches the tools and makes the key).
set -euo pipefail
cd "$(dirname "$0")"; R=../..; AAPT=$(ls $R/sdk/build-tools/*/aapt2* | head -1); BT=$(dirname "$AAPT"); JAR=$(echo $R/sdk/platform/*/android.jar); O=$R/build/pad
rm -rf $O; mkdir -p $O/c $O/assets
${PYTHON:-python} -c "import sys; sys.path.insert(0, '..'); import demo_content; demo_content.picture().save(sys.argv[1])" $O/assets/photo.png
"$AAPT" link -o $O/a.apk -I "$JAR" --manifest AndroidManifest.xml -A $O/assets -0 png
javac -nowarn -Xlint:-options -source 11 -target 11 -classpath "$JAR" -d $O/c Pad.java
java -cp $R/sdk/r8.jar com.android.tools.r8.D8 --min-api 29 --lib "$JAR" --output $O $O/c/test/pad/*.class
(cd $O && ${PYTHON:-python} -c "import zipfile; z=zipfile.ZipFile('a.apk','a'); z.write('classes.dex'); z.close()")
"$BT/zipalign" -f 4 $O/a.apk $O/b.apk
java -jar "$BT/lib/apksigner.jar" sign --ks $R/android/signing.jks --ks-pass file:$R/android/signing.pass --out $O/pad.apk $O/b.apk
