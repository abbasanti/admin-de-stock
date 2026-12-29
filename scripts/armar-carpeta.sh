#!/usr/bin/env bash
# Junta los paquetes en una carpeta ordenada: armar-carpeta.sh <origen> <destino>
set -e
IN=$1; OUT=$2
mkdir -p "$OUT"/Servidor-computadora-central/{Windows,Linux,Android} "$OUT"/Clientes/{Windows,Linux,Android}
put() { find "$IN" -type f -name "$1" -exec cp {} "$OUT/$2/" \; ; }
put 'Instalar-Servidor.exe' Servidor-computadora-central/Windows
put 'pedidos-servidor*.deb' Servidor-computadora-central/Linux
put 'pedidos-servidor*.rpm' Servidor-computadora-central/Linux
put 'Pedidos-Servidor.apk' Servidor-computadora-central/Android
put 'Instalar-Pedidos.exe' Clientes/Windows
put 'pedidos-cliente*.deb' Clientes/Linux
put 'pedidos-cliente*.rpm' Clientes/Linux
put 'Pedidos.apk' Clientes/Android
cp "$(dirname "$0")/LEEME.txt" "$OUT/"
