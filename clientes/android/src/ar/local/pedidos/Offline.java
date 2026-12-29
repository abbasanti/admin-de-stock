package ar.local.pedidos;

import android.content.Context;
import android.net.Uri;
import android.webkit.WebResourceResponse;
import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/** Guarda la pantalla de la app para poder abrirla sin Wi-Fi. Los datos los guarda la propia página. */
final class Offline {
    static WebResourceResponse load(Context context, String server, Uri url) {
        if (server.length() == 0 || url.getAuthority() == null
                || !url.getAuthority().equals(Uri.parse(server).getAuthority())) return null;
        String path = url.getPath() == null || url.getPath().length() == 0 ? "/" : url.getPath();
        String name, type;
        if (path.equals("/")) { name = "index.html"; type = "text/html"; }
        else if (path.equals("/app.js") || path.equals("/offline.js")) { name = path.substring(1); type = "text/javascript"; }
        else if (path.equals("/app.css")) { name = "app.css"; type = "text/css"; }
        else return null;
        File saved = new File(context.getFilesDir(), "offline-" + name);
        try {
            HttpURLConnection c = (HttpURLConnection) new URL(url.toString()).openConnection();
            c.setConnectTimeout(2500);
            c.setReadTimeout(5000);
            if (c.getResponseCode() != 200) return null;
            byte[] data = read(c.getInputStream());
            FileOutputStream out = new FileOutputStream(saved);
            out.write(data);
            out.close();
            return new WebResourceResponse(type, "UTF-8", new ByteArrayInputStream(data));
        } catch (IOException e) {
            try {
                return new WebResourceResponse(type, "UTF-8", new FileInputStream(saved));
            } catch (IOException none) {
                return null;
            }
        }
    }

    static byte[] read(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
        in.close();
        return out.toByteArray();
    }
}
