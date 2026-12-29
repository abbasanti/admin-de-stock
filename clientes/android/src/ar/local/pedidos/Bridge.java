package ar.local.pedidos;

import android.content.Context;
import android.webkit.JavascriptInterface;

/** Lo único que la página puede pedirle a la app: recordar la sesión para recibir avisos. */
public class Bridge {
    private final Context context;

    Bridge(Context context) {
        this.context = context.getApplicationContext();
    }

    @JavascriptInterface
    public void session(String token) {
        context.getSharedPreferences("pedidos", Context.MODE_PRIVATE).edit().putString("token", token).apply();
    }
}
