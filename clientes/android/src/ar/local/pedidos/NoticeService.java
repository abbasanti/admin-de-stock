package ar.local.pedidos;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.IBinder;
import java.net.HttpURLConnection;
import java.net.URL;
import org.json.JSONArray;
import org.json.JSONObject;

/** Pregunta a la central por avisos nuevos, también con la app cerrada. */
public class NoticeService extends Service {
    private volatile boolean running;
    private Thread thread;

    public static void start(Context context, String server) {
        if (server.length() == 0) return;
        Intent i = new Intent(context, NoticeService.class);
        if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(i);
        else context.startService(i);
    }

    public static Notification.Builder builder(Context context, String channel, String label, int importance) {
        NotificationManager m = (NotificationManager) context.getSystemService(NOTIFICATION_SERVICE);
        Notification.Builder b;
        if (Build.VERSION.SDK_INT >= 26) {
            m.createNotificationChannel(new NotificationChannel(channel, label, importance));
            b = new Notification.Builder(context, channel);
        } else {
            b = new Notification.Builder(context).setDefaults(importance > 2 ? Notification.DEFAULT_ALL : 0);
        }
        Intent open = context.getPackageManager().getLaunchIntentForPackage(context.getPackageName());
        return b.setSmallIcon(context.getApplicationInfo().icon)
                .setContentIntent(PendingIntent.getActivity(context, 0, open, PendingIntent.FLAG_IMMUTABLE));
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int id) {
        startForeground(1, builder(this, "estado", "Conexión con la central", 1)
                .setContentTitle("Avisos de Pedidos activados").build());
        if (thread == null) {
            running = true;
            thread = new Thread(new Runnable() {
                public void run() {
                    while (running) {
                        check();
                        try {
                            Thread.sleep(15000);
                        } catch (InterruptedException e) {
                            return;
                        }
                    }
                }
            });
            thread.start();
        }
        return START_STICKY;
    }

    private void check() {
        SharedPreferences p = getSharedPreferences("pedidos", MODE_PRIVATE);
        boolean central = getPackageName().endsWith(".servidor");
        String server = central ? "http://localhost:8000" : p.getString("server", "");
        String token = central ? "" : p.getString("token", "");
        if (server.length() == 0 || (!central && token.length() == 0)) return;
        // Cada usuario de este equipo lleva su propia cuenta de avisos ya vistos.
        String key = "seen" + token.hashCode();
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(server + "/api/notices?after=" + p.getLong(key, -1)).openConnection();
            c.setConnectTimeout(5000);
            c.setReadTimeout(8000);
            c.setRequestProperty("X-App", "1");
            if (token.length() > 0) c.setRequestProperty("X-Token", token);
            JSONObject data = new JSONObject(new String(Offline.read(c.getInputStream()), "UTF-8"));
            JSONArray list = data.getJSONArray("notices");
            NotificationManager m = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            for (int i = 0; i < list.length(); i++) {
                JSONObject n = list.getJSONObject(i);
                m.notify(100 + (int) n.getLong("id"), builder(this, "avisos", "Avisos", 4)
                        .setContentTitle(n.getString("title")).setContentText(n.getString("body"))
                        .setAutoCancel(true).build());
            }
            p.edit().putLong(key, data.getLong("last")).apply();
        } catch (Exception e) {
            // Sin Wi-Fi o sesión vencida: se vuelve a probar.
        }
    }

    @Override
    public void onDestroy() {
        running = false;
        if (thread != null) thread.interrupt();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
