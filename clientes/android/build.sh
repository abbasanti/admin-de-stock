#!/usr/bin/env bash
# Compila el APK en Linux con: aapt, dalvik-exchange, zipalign, apksigner y el android.jar (API 23+).
set -e
cd "$(dirname "$0")"
JAR=${ANDROID_JAR:-/usr/lib/android-sdk/platforms/android-23/android.jar}
rm -rf build && mkdir -p build/classes
javac -nowarn -source 8 -target 8 -bootclasspath "$JAR" -d build/classes src/ar/local/pedidos/*.java
dalvik-exchange --dex --min-sdk-version=24 --output=build/classes.dex build/classes
# La versión sale de VERSION (1.0.N); el código es N, que siempre crece.
V=${VERSION:-1.0.0}
sed "s/android:versionCode=\"1\" android:versionName=\"1.0\"/android:versionCode=\"$((${V##*.} + 1))\" android:versionName=\"$V\"/" AndroidManifest.xml > build/AndroidManifest.xml
aapt package -f -M build/AndroidManifest.xml -S res -I "$JAR" -F build/unsigned.apk
(cd build && aapt add unsigned.apk classes.dex >/dev/null)
zipalign -f 4 build/unsigned.apk build/aligned.apk
# La misma firma permite instalar versiones nuevas encima. Guardá firma.jks.
[ -f firma.jks ] || keytool -genkeypair -keystore firma.jks -storepass "${KS_PASS:-pedidos123}" -keypass "${KS_PASS:-pedidos123}" -alias pedidos -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Pedidos"
apksigner sign --ks firma.jks --ks-pass pass:"${KS_PASS:-pedidos123}" --out build/Pedidos.apk build/aligned.apk
echo "Listo: build/Pedidos.apk"
