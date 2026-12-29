# Pedidos y faltantes (red local)

## Puesta en marcha en la computadora central
1. Instalá Python 3.10 o superior (en Windows, marcá "Add Python to PATH").
2. Ejecutá `run.bat` (Windows) o `./run.sh` (Linux). La primera vez instala lo necesario (requiere internet).
3. En esa computadora abrí `http://localhost:8000`. Entrás con todos los permisos.
4. En **Usuarios**, creá uno para cada persona y marcá sus permisos.
5. Averiguá la IP de la central (`hostname -I` en Linux, `ipconfig` en Windows) y, si podés, fijala en el router para que no cambie.
6. Si otros equipos no conectan, abrí el puerto:
   - Fedora: `sudo firewall-cmd --add-port=8000/tcp --permanent && sudo firewall-cmd --reload`
   - Windows: aceptá el aviso del firewall para redes privadas.

## Otros equipos
- **Android:** instalá `Pedidos.apk` (hay que permitir "instalar apps desconocidas") y escribí `IP:8000`.
- **PC, iPhone y Mac:** abrí `http://IP:8000` en el navegador.

## Permisos
- **Mismos permisos que la computadora central:** ese usuario tiene todo, incluso crear y quitar usuarios, pero solo conectado por la red local.
  Fuera de ella (por ejemplo por Tailscale) tiene únicamente los permisos tildados.
- **Eliminar faltantes:** en depósito, con permiso de avisar faltantes o de depósito; esperando pedido, con avisar faltantes o armar pedidos;
  ya dentro de un pedido, solo con armar pedidos. Lo eliminado queda en el historial y se puede reabrir.

## Circuito de un pedido al proveedor
1. El repositor avisa el faltante ("-" si no sabe la cantidad). Puede ir a depósito o directo al encargado (poco stock).
2. Quien arma pedidos tilda productos y toca **Armar pedido**, con o sin proveedor.
3. En **Pedidos a proveedor** ajusta, agrega o quita productos y los reparte entre proveedores.
4. **Marcar como enviado**, y después **Llegó** por producto (admite entregas parciales) o **Llegó todo**.

La app no le manda nada al proveedor: "enviado" solo registra que ya le hiciste el pedido.

## Respaldo
En la pestaña **Respaldo** (central o usuario con acceso total), tocá **Crear respaldo .zip** y descargalo.
Hacelo seguido y guardalo fuera de la computadora. El archivo incluye datos de clientes y usuarios: no lo compartas.

## Pasar el servidor a otra computadora
1. Avisá que nadie cargue nada. En la computadora vieja, creá un respaldo, descargalo y cerrá el servidor.
2. En la nueva, instalá la app (pasos de "Puesta en marcha") y abrí `http://localhost:8000`.
3. En **Respaldo**, elegí el .zip y tocá **Restaurar**.
4. Poné en los otros equipos la IP nueva (en Android: menú → Cambiar dirección) y abrí el puerto en el firewall.

El archivo `.env` no va en el respaldo: si lo cambiaste, copialo a mano.
Antes de restaurar, la app guarda lo que había en `data/backups/antes-de-restaurar-….zip`.

## Seguridad
La conexión es HTTP sin cifrar: usala solo en la red del local (con clave de Wi-Fi) o a través de Tailscale.
No abras el puerto 8000 en el router.
La computadora central entra sin clave; si la usa gente que no debería tener acceso total, poné `CENTRAL_SIN_CLAVE=0` en `.env`.

## Versión anterior
Esta versión usa una base nueva (`data/app.db`): no importa los datos de la anterior.
