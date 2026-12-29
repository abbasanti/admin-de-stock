#!/usr/bin/env bash
# Genera el instalador de Windows desde Linux. Necesita Go y makensis.
set -e
cd "$(dirname "$0")"
mkdir -p build
${RSRC:-go run github.com/akavel/rsrc@v0.10.2} -manifest app.manifest -ico icon.ico -arch amd64 -o rsrc_windows_amd64.syso
GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -trimpath -ldflags "-H windowsgui -s -w -X main.version=${VERSION:-0.0.0}" -o build/Pedidos.exe .
makensis -V2 -DVERSION="${VERSION:-0.0.0}" installer.nsi
