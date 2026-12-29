package ar.local.pedidos.servidor;

import android.app.AlertDialog;
import android.content.Intent;
import android.os.Bundle;
import android.view.Menu;
import android.view.MenuItem;
import ar.local.pedidos.MainActivity;
import com.chaquo.python.Python;

/** La central en un teléfono o tablet: muestra la app y mantiene el servidor prendido. */
public class ServerActivity extends MainActivity {
    @Override
    protected void onCreate(Bundle state) {
        ServerService.start(this);
        super.onCreate(state);
    }

    @Override
    protected String server() {
        return "http://localhost:8000";
    }

    @Override
    protected String apkName() {
        return "Pedidos-Servidor.apk";
    }

    @Override
    protected void askServer() {
    }

    /** El servidor tarda unos segundos en arrancar. */
    @Override
    protected void connectionError() {
        web().postDelayed(new Runnable() {
            public void run() {
                web().loadUrl(server());
            }
        }, 1500);
    }

    @Override
    public boolean onCreateOptionsMenu(Menu menu) {
        menu.add(0, 1, 0, "Recargar");
        menu.add(0, 3, 1, "Dirección para los clientes");
        menu.add(0, 4, 2, "Iniciar con el equipo").setCheckable(true);
        menu.add(0, 5, 3, "Apagar el servidor");
        return true;
    }

    @Override
    public boolean onPrepareOptionsMenu(Menu menu) {
        menu.findItem(4).setChecked(BootReceiver.enabled(this));
        return true;
    }

    @Override
    public boolean onOptionsItemSelected(MenuItem item) {
        if (item.getItemId() == 1) web().loadUrl(server());
        if (item.getItemId() == 3 && Python.isStarted())
            new AlertDialog.Builder(this).setTitle("En los demás equipos escribí")
                    .setMessage(Python.getInstance().getModule("android_main").callAttr("ips").toString())
                    .setPositiveButton("Listo", null).show();
        if (item.getItemId() == 4) BootReceiver.set(this, !BootReceiver.enabled(this));
        if (item.getItemId() == 5) {
            stopService(new Intent(this, ServerService.class));
            stopService(new Intent(this, ar.local.pedidos.NoticeService.class));
            finishAndRemoveTask();
            // Python no se puede reiniciar dentro del mismo proceso.
            android.os.Process.killProcess(android.os.Process.myPid());
        }
        return true;
    }
}
