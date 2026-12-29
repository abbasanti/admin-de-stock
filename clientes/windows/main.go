//go:build windows

// Cliente de escritorio de Pedidos y faltantes para Windows (WebView2).
package main

import (
	"encoding/json"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unsafe"

	webview2 "github.com/jchv/go-webview2"
	"golang.org/x/sys/windows"
)

func dataDir() string {
	d := filepath.Join(os.Getenv("LOCALAPPDATA"), "PedidosCliente")
	os.MkdirAll(d, 0o700)
	return d
}

func configFile() string { return filepath.Join(dataDir(), "servidor.txt") }

func loadServer() string {
	b, _ := os.ReadFile(configFile())
	return strings.TrimSpace(string(b))
}

func normalize(s string) string {
	s = strings.TrimRight(strings.TrimSpace(s), "/")
	if s != "" && !strings.Contains(s, "://") {
		s = "http://" + s
	}
	u, err := url.Parse(s)
	if err != nil || u.Host == "" || (u.Scheme != "http" && u.Scheme != "https") {
		return ""
	}
	return s
}

func reachable(server string) bool {
	client := &http.Client{Timeout: 4 * time.Second, Transport: &http.Transport{Proxy: nil}}
	r, err := client.Get(server)
	if err != nil {
		return false
	}
	r.Body.Close()
	return r.StatusCode == 200
}

func message(text string) {
	t, _ := windows.UTF16PtrFromString(text)
	c, _ := windows.UTF16PtrFromString("Pedidos y faltantes")
	windows.MessageBox(0, t, c, windows.MB_OK|windows.MB_ICONWARNING)
}

const setupPage = `<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{font-family:Segoe UI,sans-serif;background:#1f2937;margin:0;display:grid;place-items:center;height:100vh}
form{background:#fff;padding:24px;border-radius:12px;width:min(420px,90vw);box-sizing:border-box}
input,button{font:inherit;padding:10px;border-radius:6px;border:1px solid #cbd5e1;box-sizing:border-box;width:100%;margin-top:8px}
button{background:#2563eb;color:#fff;border:0}p{color:#b91c1c}small{color:#6b7280}</style></head>
<body><form><h2>Computadora central</h2><p id="m"></p>
<input id="a" placeholder="192.168.1.10:8000" autofocus><button>Conectar</button>
<p><small>F5 recarga. Ctrl+Shift+S cambia la dirección.</small></p></form>
<script>
document.getElementById('a').value = %VALUE%;
document.getElementById('m').textContent = %MESSAGE%;
document.querySelector('form').onsubmit = async e => {
  e.preventDefault();
  const m = document.getElementById('m'); m.textContent = 'Conectando…';
  const err = await pedidosConnect(document.getElementById('a').value);
  if (err) m.textContent = err;
};
</script></body></html>`

// Atajos de teclado y apertura de facturas en el navegador del sistema.
const initJS = `
addEventListener('keydown', e => {
  if (e.ctrlKey && e.shiftKey && e.code === 'KeyS') { e.preventDefault(); pedidosSetup(); }
});
addEventListener('click', e => {
  const a = e.target.closest && e.target.closest('a[target=_blank]');
  if (a) { e.preventDefault(); pedidosOpen(a.href); }
}, true);
`

func main() {
	w := webview2.NewWithOptions(webview2.WebViewOptions{
		AutoFocus: true,
		DataPath:  filepath.Join(dataDir(), "webview"),
		WindowOptions: webview2.WindowOptions{
			Title: "Pedidos y faltantes", Width: 1100, Height: 760, IconId: 2, Center: true,
		},
	})
	if w == nil {
		message("No se pudo iniciar. Instalá \"Microsoft Edge WebView2 Runtime\" desde\nhttps://developer.microsoft.com/microsoft-edge/webview2/")
		return
	}
	defer w.Destroy()

	quote := func(s string) string { b, _ := json.Marshal(s); return string(b) }
	setup := func(msg string) {
		page := strings.Replace(setupPage, "%VALUE%", quote(strings.TrimPrefix(loadServer(), "http://")), 1)
		w.SetHtml(strings.Replace(page, "%MESSAGE%", quote(msg), 1))
	}

	w.Bind("pedidosConnect", func(address string) string {
		server := normalize(address)
		if server == "" {
			return "Escribí una dirección como 192.168.1.10:8000"
		}
		if !reachable(server) {
			return "No se puede conectar. Revisá que la computadora central esté prendida y que estés en la red del local."
		}
		if err := os.WriteFile(configFile(), []byte(server), 0o600); err != nil {
			return "No se pudo guardar la dirección"
		}
		w.Dispatch(func() { w.Navigate(server) })
		return ""
	})
	w.Bind("pedidosSetup", func() { w.Dispatch(func() { setup("") }) })
	w.Bind("pedidosOpen", func(link string) {
		// Solo enlaces de descarga del propio servidor.
		if strings.HasPrefix(link, loadServer()+"/d/") {
			openURL(link)
		}
	})
	w.Bind("pedidosNotify", notify)
	w.Init(initJS)

	server := loadServer()
	switch {
	case server == "":
		setup("")
	case !reachable(server):
		setup("No se puede conectar. Revisá que la computadora central esté prendida.")
	default:
		w.Navigate(server)
	}
	go checkUpdate(func() { w.Dispatch(w.Terminate) })
	w.Run()
}

// notify muestra un aviso de Windows. Los textos viajan como variables de entorno, no dentro del comando.
func notify(title, body string) {
	const script = `Add-Type -AssemblyName System.Windows.Forms,System.Drawing
$n = New-Object System.Windows.Forms.NotifyIcon
$n.Icon = [System.Drawing.SystemIcons]::Information
$n.Visible = $true
$n.ShowBalloonTip(8000, $env:AVISO_TITULO, $env:AVISO_TEXTO, 'Info')
Start-Sleep -Seconds 9
$n.Dispose()`
	cmd := exec.Command("powershell", "-NoProfile", "-NonInteractive", "-Command", script)
	cmd.Env = append(os.Environ(), "AVISO_TITULO="+title, "AVISO_TEXTO="+body)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	if cmd.Start() == nil {
		go cmd.Wait()
	}
}

func openURL(link string) {
	verb, _ := windows.UTF16PtrFromString("open")
	target, err := windows.UTF16PtrFromString(link)
	if err != nil {
		return
	}
	shell := windows.NewLazySystemDLL("shell32.dll").NewProc("ShellExecuteW")
	shell.Call(0, uintptr(unsafe.Pointer(verb)), uintptr(unsafe.Pointer(target)), 0, 0, uintptr(syscall.SW_SHOWNORMAL))
}
