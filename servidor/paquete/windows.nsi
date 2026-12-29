Unicode true
!include "MUI2.nsh"
!define APP "Pedidos (servidor)"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\PedidosServidor"
Name "${APP}"
!ifndef VERSION
  !define VERSION "0.0.0"
!endif
OutFile "build/Instalar-Servidor.exe"
InstallDir "$LOCALAPPDATA\Programs\PedidosServidor"
InstallDirRegKey HKCU "${KEY}" "InstallLocation"
RequestExecutionLevel user
!define MUI_ICON "../../clientes/windows/icon.ico"
!define MUI_UNICON "../../clientes/windows/icon.ico"
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\PedidosServidor.exe"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

Section "Servidor"
  SectionIn RO
  nsExec::Exec 'taskkill /F /IM PedidosServidor.exe'
  Sleep 1500
  SetOutPath "$INSTDIR"
  File "dist/PedidosServidor.exe"
  WriteUninstaller "$INSTDIR\Desinstalar.exe"
  CreateShortcut "$SMPROGRAMS\${APP}.lnk" "$INSTDIR\PedidosServidor.exe"
  CreateShortcut "$DESKTOP\${APP}.lnk" "$INSTDIR\PedidosServidor.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
  IfSilent 0 +2
    Exec '"$INSTDIR\PedidosServidor.exe" --segundo-plano'
SectionEnd

; En una actualización (silenciosa) no se tocan las opciones que ya elegiste.
Section "Iniciar con Windows"
  IfSilent +2
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "PedidosServidor" '"$INSTDIR\PedidosServidor.exe" --segundo-plano'
SectionEnd

Section "Permitir a los clientes en el firewall"
  IfSilent +2
    ExecShellWait "runas" "netsh" 'advfirewall firewall add rule name="PedidosServidor" dir=in action=allow protocol=TCP localport=8000,8443 profile=any remoteip=localsubnet' SW_HIDE
SectionEnd

; Los datos (%LOCALAPPDATA%\PedidosServidor) NO se borran al desinstalar.
Section "Uninstall"
  nsExec::Exec 'taskkill /F /IM PedidosServidor.exe'
  Sleep 1500
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "PedidosServidor"
  ExecShellWait "runas" "netsh" 'advfirewall firewall delete rule name="PedidosServidor"' SW_HIDE
  Delete "$INSTDIR\PedidosServidor.exe"
  Delete "$INSTDIR\Desinstalar.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\${APP}.lnk"
  Delete "$DESKTOP\${APP}.lnk"
  DeleteRegKey HKCU "${KEY}"
SectionEnd
