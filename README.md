# Pedidos y faltantes

- `servidor/`: la app de la computadora central.
- `clientes/`: Android, Windows y Linux.
- `.github/workflows/paquetes.yml`: genera todos los instaladores.

## Usar el workflow
1. Creá un repositorio y subí esta carpeta, incluida `.github`:

       git init -b main && git add . && git commit -m "Primera version"
       git remote add origin https://github.com/TU-USUARIO/pedidos.git
       git push -u origin main

2. En **Settings → Secrets and variables → Actions** creá `FIRMA_JKS_BASE64` (el contenido de `firma_base64.txt`)
   y `FIRMA_PASS` (la clave de esa firma). Sin esto, cada APK sale con una firma distinta.
3. En **Actions → Paquetes** se ejecuta solo con cada push. Al terminar, descargá `Pedidos-completo`.
4. Cada cambio en `main` publica solo una versión `1.0.N` en **Releases**, y las apps instaladas la ofrecen
   como actualización. El repositorio tiene que ser **público** para que puedan consultarla.
