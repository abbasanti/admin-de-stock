#!/usr/bin/env bash
# Genera el .deb y el .rpm. Necesita dpkg-deb y rpmbuild.
set -e
cd "$(dirname "$0")"
V=${VERSION:-1.0.0}
rm -rf build && mkdir -p build/root/usr/{bin,share/applications,share/icons/hicolor/256x256/apps}
install -m755 pedidos-cliente build/root/usr/bin/
sed -i "s/^VERSION = .*/VERSION = \"${VERSION:-0.0.0}\"/" build/root/usr/bin/pedidos-cliente
install -m644 pedidos-cliente.desktop build/root/usr/share/applications/
install -m644 pedidos-cliente.png build/root/usr/share/icons/hicolor/256x256/apps/

cp -a build/root build/deb && mkdir build/deb/DEBIAN
cat > build/deb/DEBIAN/control <<CTL
Package: pedidos-cliente
Version: $V
Architecture: all
Maintainer: Pedidos y faltantes <local@localhost>
Depends: python3, python3-gi, gir1.2-gtk-3.0, gir1.2-webkit2-4.1, libnotify-bin
Section: misc
Priority: optional
Description: Cliente de escritorio de Pedidos y faltantes
 Se conecta a la computadora central del local.
CTL
dpkg-deb --root-owner-group --build build/deb build/pedidos-cliente_${V}_all.deb

cat > build/pedidos.spec <<SPEC
Name: pedidos-cliente
Version: $V
Release: 1
Summary: Cliente de escritorio de Pedidos y faltantes
License: Proprietary
BuildArch: noarch
Requires: python3 python3-gobject gtk3 webkit2gtk4.1 libnotify
AutoReqProv: no
%global __brp_mangle_shebangs %{nil}
%description
Se conecta a la computadora central del local.
%install
cp -a $PWD/build/root/. %{buildroot}/
%files
/usr/bin/pedidos-cliente
/usr/share/applications/pedidos-cliente.desktop
/usr/share/icons/hicolor/256x256/apps/pedidos-cliente.png
SPEC
rpmbuild -bb --define "_topdir $PWD/build/rpm" --define "_build_id_links none" build/pedidos.spec >build/rpm.log 2>&1 || { cat build/rpm.log; exit 1; }
cp build/rpm/RPMS/noarch/*.rpm build/
ls build/*.deb build/*.rpm
