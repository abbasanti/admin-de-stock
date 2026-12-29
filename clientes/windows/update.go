//go:build windows

package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"time"

	"golang.org/x/sys/windows"
)

var version = "0.0.0" // la completa build.sh

const releases = "https://api.github.com/repos/abbasanti/admin-de-stock/releases/latest"

func newer(a, b string) bool {
	x, y := strings.Split(a, "."), strings.Split(b, ".")
	for i := 0; i < len(x) && i < len(y); i++ {
		m, _ := strconv.Atoi(x[i])
		n, _ := strconv.Atoi(y[i])
		if m != n {
			return m > n
		}
	}
	return len(x) > len(y)
}

// checkUpdate pregunta a GitHub y, si aceptás, instala y cierra la app.
func checkUpdate(quit func()) {
	if version == "0.0.0" {
		return
	}
	client := &http.Client{Timeout: 5 * time.Minute}
	r, err := client.Get(releases)
	if err != nil {
		return
	}
	defer r.Body.Close()
	var release struct {
		Tag    string `json:"tag_name"`
		Assets []struct {
			Name   string `json:"name"`
			URL    string `json:"browser_download_url"`
			Digest string `json:"digest"`
		} `json:"assets"`
	}
	if json.NewDecoder(r.Body).Decode(&release) != nil {
		return
	}
	latest := strings.TrimPrefix(release.Tag, "v")
	if !newer(latest, version) {
		return
	}
	for _, a := range release.Assets {
		if a.Name != "Instalar-Pedidos.exe" {
			continue
		}
		text, _ := windows.UTF16PtrFromString("Hay una versión nueva (" + latest + "). ¿Actualizar ahora?")
		title, _ := windows.UTF16PtrFromString("Pedidos y faltantes")
		answer, _ := windows.MessageBox(0, text, title, windows.MB_YESNO|windows.MB_ICONQUESTION)
		if answer != 6 { // IDYES
			return
		}
		if err := install(client, a.URL, a.Digest); err != nil {
			message("No se pudo actualizar. Probá más tarde.")
			return
		}
		quit()
		return
	}
}

func install(client *http.Client, url, digest string) error {
	r, err := client.Get(url)
	if err != nil {
		return err
	}
	defer r.Body.Close()
	data, err := io.ReadAll(r.Body)
	if err != nil {
		return err
	}
	sum := sha256.Sum256(data)
	if r.StatusCode != 200 || (digest != "" && digest != "sha256:"+hex.EncodeToString(sum[:])) {
		return io.ErrUnexpectedEOF
	}
	f, err := os.CreateTemp("", "Instalar-Pedidos-*.exe")
	if err != nil {
		return err
	}
	_, err = f.Write(data)
	f.Close()
	if err != nil {
		return err
	}
	return exec.Command(f.Name(), "/S").Start()
}
