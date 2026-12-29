#!/usr/bin/env bash
# Arma .deb y .rpm del servidor a partir de dist/pedidos-servidor (ver compilar.py).
set -e
cd "$(dirname "$0")"
V=${VERSION:-1.0.0}
ICON=../../clientes/linux/pedidos-cliente.png
rm -rf build && mkdir -p build/root/usr/{bin,share/applications,share/icons/hicolor/256x256/apps}
install -m755 dist/pedidos-servidor build/root/usr/bin/
install -m644 $ICON build/root/usr/share/icons/hicolor/256x256/apps/pedidos-servidor.png
cat > build/root/usr/share/applications/pedidos-servidor.desktop <<DESK
[Desktop Entry]
Type=Application
Name=Pedidos (servidor)
Comment=Computadora central del local
Exec=pedidos-servidor
Icon=pedidos-servidor
Terminal=false
Categories=Office;
Actions=iniciar;noiniciar;actualizar;detener;

[Desktop Action iniciar]
Name=Iniciar con el equipo
Exec=pedidos-servidor --iniciar-con-el-equipo

[Desktop Action noiniciar]
Name=No iniciar con el equipo
Exec=pedidos-servidor --no-iniciar-con-el-equipo

[Desktop Action actualizar]
Name=Buscar actualizaciones
Exec=pedidos-servidor --actualizar

[Desktop Action detener]
Name=Apagar el servidor
Exec=pedidos-servidor --detener
DESK
cp -a build/root build/deb && mkdir build/deb/DEBIAN
cat > build/deb/DEBIAN/control <<CTL
Package: pedidos-servidor
Version: $V
Architecture: amd64
Maintainer: Pedidos y faltantes <local@localhost>
Depends: libc6, zlib1g, libnotify-bin
Section: misc
Priority: optional
Description: Servidor de Pedidos y faltantes
 Se instala en la computadora central.
CTL
dpkg-deb --root-owner-group --build build/deb build/pedidos-servidor_${V}_amd64.deb
cat > build/servidor.spec <<SPEC
%global debug_package %{nil}
%global __os_install_post %{nil}
Name: pedidos-servidor
Version: $V
Release: 1
Summary: Servidor de Pedidos y faltantes
License: Proprietary
AutoReqProv: no
Requires: glibc zlib libnotify
%description
Se instala en la computadora central.
%install
cp -a $PWD/build/root/. %{buildroot}/
%files
/usr/bin/pedidos-servidor
/usr/share/applications/pedidos-servidor.desktop
/usr/share/icons/hicolor/256x256/apps/pedidos-servidor.png
SPEC
rpmbuild -bb --target x86_64 --define "_topdir $PWD/build/rpm" --define "_build_id_links none" build/servidor.spec >build/rpm.log 2>&1 || { cat build/rpm.log; exit 1; }
cp build/rpm/RPMS/x86_64/*.rpm build/
ls build/*.deb build/*.rpm
