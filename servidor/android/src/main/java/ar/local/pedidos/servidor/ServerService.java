package ar.local.pedidos.servidor;

import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;

public class ServerService extends Service {
    private Thread thread;
    private PowerManager.WakeLock wake;
    private WifiManager.WifiLock wifi;

    static void start(Context context) {
        Intent i = new Intent(context, ServerService.class);
        if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(i);
        else context.startService(i);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int id) {
        startForeground(2, ar.local.pedidos.NoticeService.builder(this, "servidor", "Servidor", 1).setContentTitle("Servidor de Pedidos encendido")
                .setContentText("Dejá este equipo enchufado y conectado al Wi-Fi.").build());
        if (thread != null) return START_STICKY;
        // Sin esto, con la pantalla apagada los clientes dejan de poder conectarse.
        wake = ((PowerManager) getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "pedidos:servidor");
        wake.acquire();
        wifi = ((WifiManager) getApplicationContext().getSystemService(WIFI_SERVICE))
                .createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "pedidos:servidor");
        wifi.acquire();
        thread = new Thread(new Runnable() {
            public void run() {
                try {
                    File app = new File(getFilesDir(), "app");
                    copyAssets("", app);
                    if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
                    Python.getInstance().getModule("android_main").callAttr("start",
                            new File(getFilesDir(), "data").getPath(), app.getPath());
                } catch (Exception e) {
                    android.util.Log.e("pedidos", "El servidor no pudo arrancar", e);
                }
            }
        });
        thread.start();
        ar.local.pedidos.NoticeService.start(this, "http://localhost:8000");
        return START_STICKY;
    }

    private void copyAssets(String path, File target) throws IOException {
        String[] children = getAssets().list(path);
        if (path.length() == 0) {
            for (String name : new String[]{"web", "schema.sql"}) copyAssets(name, new File(target, name));
        } else if (children != null && children.length > 0) {
            for (String name : children) copyAssets(path + "/" + name, new File(target, name));
        } else {
            target.getParentFile().mkdirs();
            InputStream in = getAssets().open(path);
            OutputStream out = new FileOutputStream(target);
            byte[] buffer = new byte[8192];
            for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
            in.close();
            out.close();
        }
    }

    @Override
    public void onDestroy() {
        if (wake != null && wake.isHeld()) wake.release();
        if (wifi != null && wifi.isHeld()) wifi.release();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
