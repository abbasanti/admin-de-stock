package ar.local.pedidos.servidor;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Prende el servidor al encender el equipo (y después de actualizar la app). */
public class BootReceiver extends BroadcastReceiver {
    static boolean enabled(Context c) {
        return c.getSharedPreferences("servidor", Context.MODE_PRIVATE).getBoolean("boot", true);
    }

    static void set(Context c, boolean on) {
        c.getSharedPreferences("servidor", Context.MODE_PRIVATE).edit().putBoolean("boot", on).apply();
    }

    @Override
    public void onReceive(Context context, Intent intent) {
        if (enabled(context)) ServerService.start(context);
    }
}
