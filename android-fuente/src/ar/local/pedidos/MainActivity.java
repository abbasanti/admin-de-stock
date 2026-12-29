package ar.local.pedidos;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.DialogInterface;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.provider.MediaStore;
import android.text.InputType;
import android.view.Menu;
import android.view.MenuItem;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.Toast;
import java.io.File;

public class MainActivity extends Activity {
    private static final int PICK = 1, CAMERA = 2;
    private WebView web;
    private ValueCallback<Uri[]> pending;
    private AlertDialog dialog;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        setContentView(web);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, String url) {
                Uri u = Uri.parse(url);
                Uri home = Uri.parse(server());
                boolean same = u.getAuthority() != null && u.getAuthority().equals(home.getAuthority());
                if (same && !String.valueOf(u.getPath()).startsWith("/d/")) return false;
                // Facturas y enlaces externos se abren en el navegador.
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, u));
                } catch (ActivityNotFoundException e) {
                    toast("No hay una app para abrir el archivo");
                }
                return true;
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) connectionError();
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> callback, FileChooserParams p) {
                if (pending != null) pending.onReceiveValue(null);
                pending = callback;
                try {
                    if (p.isCaptureEnabled()) {
                        new File(getCacheDir(), PhotoProvider.NAME).delete();
                        Intent i = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
                        i.putExtra(MediaStore.EXTRA_OUTPUT, PhotoProvider.URI);
                        i.setClipData(ClipData.newRawUri("", PhotoProvider.URI));
                        i.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                        startActivityForResult(i, CAMERA);
                    } else {
                        Intent i = p.createIntent();
                        String[] types = p.getAcceptTypes();
                        if (types.length == 0 || types[0].length() == 0) i.setType("*/*");
                        if (p.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                        startActivityForResult(i, PICK);
                    }
                } catch (ActivityNotFoundException e) {
                    pending.onReceiveValue(null);
                    pending = null;
                    toast("No se encontró cámara o selector de archivos");
                }
                return true;
            }
        });

        if (server().length() == 0) askServer();
        else web.loadUrl(server());
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (pending == null) return;
        Uri[] uris = null;
        if (result == RESULT_OK) {
            if (request == CAMERA) {
                if (new File(getCacheDir(), PhotoProvider.NAME).length() > 0) uris = new Uri[]{PhotoProvider.URI};
            } else if (data != null && data.getClipData() != null) {
                ClipData c = data.getClipData();
                uris = new Uri[c.getItemCount()];
                for (int i = 0; i < uris.length; i++) uris[i] = c.getItemAt(i).getUri();
            } else if (data != null && data.getData() != null) {
                uris = new Uri[]{data.getData()};
            }
        }
        pending.onReceiveValue(uris);
        pending = null;
    }

    private String server() {
        return getPreferences(MODE_PRIVATE).getString("server", "");
    }

    private void askServer() {
        if (dialog != null && dialog.isShowing()) return;
        final EditText in = new EditText(this);
        in.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        in.setHint("192.168.1.10:8000");
        in.setText(server().replace("http://", ""));
        dialog = new AlertDialog.Builder(this)
                .setTitle("Dirección de la computadora central")
                .setView(in)
                .setPositiveButton("Conectar", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        String url = in.getText().toString().trim();
                        if (url.length() == 0) return;
                        if (!url.startsWith("http://") && !url.startsWith("https://")) url = "http://" + url;
                        while (url.endsWith("/")) url = url.substring(0, url.length() - 1);
                        getPreferences(MODE_PRIVATE).edit().putString("server", url).apply();
                        web.loadUrl(url);
                    }
                })
                .setNegativeButton("Cancelar", null)
                .show();
    }

    private void connectionError() {
        if (dialog != null && dialog.isShowing()) return;
        dialog = new AlertDialog.Builder(this)
                .setTitle("No se puede conectar")
                .setMessage("Revisá que la computadora central esté prendida y que estés en el Wi-Fi del local.")
                .setPositiveButton("Reintentar", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        web.loadUrl(server());
                    }
                })
                .setNegativeButton("Cambiar dirección", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        dialog = null;
                        web.post(new Runnable() {
                            public void run() {
                                askServer();
                            }
                        });
                    }
                })
                .show();
    }

    @Override
    public boolean onCreateOptionsMenu(Menu menu) {
        menu.add(0, 1, 0, "Recargar");
        menu.add(0, 2, 1, "Cambiar dirección");
        return true;
    }

    @Override
    public boolean onOptionsItemSelected(MenuItem item) {
        if (item.getItemId() == 1 && server().length() > 0) web.loadUrl(server());
        else askServer();
        return true;
    }

    /** Atrás cierra el cuadro abierto en la página; si no hay ninguno, sale. */
    @Override
    public void onBackPressed() {
        web.evaluateJavascript("(function(){var d=document.querySelector('dialog[open]');if(d){d.close();return true}return false})()",
                new ValueCallback<String>() {
                    public void onReceiveValue(String closed) {
                        if (!"true".equals(closed)) MainActivity.super.onBackPressed();
                    }
                });
    }

    private void toast(String text) {
        Toast.makeText(this, text, Toast.LENGTH_LONG).show();
    }
}
