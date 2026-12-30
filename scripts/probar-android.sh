#!/usr/bin/env bash
# Instala el APK del servidor en un emulador y comprueba que responde.
set -ex
adb install -g "$1"
adb shell am start -n ar.local.pedidos.servidor/.ServerActivity
adb forward tcp:8000 tcp:8000
adb forward tcp:8443 tcp:8443
for i in $(seq 60); do curl -fs -H 'X-App: 1' http://localhost:8000/api/me && break; sleep 3; done
curl -fsS -H 'X-App: 1' -H 'Content-Type: application/json' -d '{"description":"Prueba","route":"proveedor"}' http://localhost:8000/api/requests || { adb logcat -d | grep -iE "python|pedidos|AndroidRuntime" | tail -60; exit 1; }
curl -fsS http://localhost:8000/ > /dev/null
# el Excel también tiene que generarse dentro de Android
post() { curl -fsS -H 'X-App: 1' -H 'Content-Type: application/json' -d "$2" "http://localhost:8000/api/$1"; }
post supplier-orders '{"request_ids":[1],"supplier_id":null}'
post supplier-excel '{}' | grep -q /d/ || { adb logcat -d | grep -iE "python|openpyxl" | tail -40; exit 1; }
curl -fsSk https://localhost:8443/ > /dev/null || adb logcat -d | grep -iE "https|python" | tail -20
