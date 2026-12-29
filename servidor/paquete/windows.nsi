Unicode true
!include "MUI2.nsh"
!define APP "Pedidos (servidor)"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\PedidosServidor"
Name "${APP}"
OutFile "build/Instalar-Servidor.exe"
InstallDir "$LOCALAPPDATA\Programs\PedidosServidor"
RequestExecutionLevel user
!define MUI_ICON "../../clientes/windows/icon.ico"
!define MUI_UNICON "../../clientes/windows/icon.ico"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\PedidosServidor.exe"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

Section
  SetOutPath "$INSTDIR"
  File "dist/PedidosServidor.exe"
  WriteUninstaller "$INSTDIR\Desinstalar.exe"
  CreateShortcut "$SMPROGRAMS\${APP}.lnk" "$INSTDIR\PedidosServidor.exe"
  CreateShortcut "$DESKTOP\${APP}.lnk" "$INSTDIR\PedidosServidor.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "1.0.0"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
SectionEnd

; Los datos (%LOCALAPPDATA%\PedidosServidor) NO se borran al desinstalar.
Section "Uninstall"
  Delete "$INSTDIR\PedidosServidor.exe"
  Delete "$INSTDIR\Desinstalar.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\${APP}.lnk"
  Delete "$DESKTOP\${APP}.lnk"
  DeleteRegKey HKCU "${KEY}"
SectionEnd
