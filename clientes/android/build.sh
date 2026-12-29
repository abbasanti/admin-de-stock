#!/usr/bin/env bash
# Compila el APK del cliente. Necesita JDK y el SDK de Android (plataforma y build-tools 34).
set -e
cd "$(dirname "$0")"
SDK=${ANDROID_HOME:?Definí ANDROID_HOME con la carpeta del SDK de Android}
JAR=$SDK/platforms/android-34/android.jar
BT=$SDK/build-tools/$(ls "$SDK/build-tools" | grep '^34\.' | sort -V | tail -1)
rm -rf build && mkdir -p build/classes
javac -nowarn -source 8 -target 8 -bootclasspath "$JAR" -d build/classes src/ar/local/pedidos/*.java
"$BT/d8" --min-api 24 --lib "$JAR" --output build $(find build/classes -name '*.class')
# La versión sale de VERSION (1.0.N); el código es N, que siempre crece.
V=${VERSION:-1.0.0}
sed "s/android:versionCode=\"1\" android:versionName=\"1.0\"/android:versionCode=\"$((${V##*.} + 1))\" android:versionName=\"$V\"/" AndroidManifest.xml > build/AndroidManifest.xml
"$BT/aapt" package -f -M build/AndroidManifest.xml -S res -I "$JAR" -F build/unsigned.apk
(cd build && "$BT/aapt" add unsigned.apk classes.dex >/dev/null)
"$BT/zipalign" -f 4 build/unsigned.apk build/aligned.apk
# La misma firma permite instalar versiones nuevas encima. Guardá firma.jks.
[ -f firma.jks ] || keytool -genkeypair -keystore firma.jks -storepass "${KS_PASS:-pedidos123}" -keypass "${KS_PASS:-pedidos123}" -alias pedidos -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Pedidos"
"$BT/apksigner" sign --ks firma.jks --ks-pass pass:"${KS_PASS:-pedidos123}" --out build/Pedidos.apk build/aligned.apk
echo "Listo: build/Pedidos.apk"
