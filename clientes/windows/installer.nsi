Unicode true
!include "MUI2.nsh"
!define APP "Pedidos y faltantes"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\PedidosCliente"
Name "${APP}"
!ifndef VERSION
  !define VERSION "0.0.0"
!endif
OutFile "build/Instalar-Pedidos.exe"
InstallDir "$LOCALAPPDATA\Programs\PedidosCliente"
InstallDirRegKey HKCU "${KEY}" "InstallLocation"
RequestExecutionLevel user
!define MUI_ICON "icon.ico"
!define MUI_UNICON "icon.ico"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\Pedidos.exe"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

Section
  IfSilent 0 +2
    Sleep 2000
  SetOutPath "$INSTDIR"
  File "build/Pedidos.exe"
  WriteUninstaller "$INSTDIR\Desinstalar.exe"
  CreateDirectory "$SMPROGRAMS\${APP}"
  CreateShortcut "$SMPROGRAMS\${APP}\${APP}.lnk" "$INSTDIR\Pedidos.exe"
  CreateShortcut "$SMPROGRAMS\${APP}\Desinstalar.lnk" "$INSTDIR\Desinstalar.exe"
  CreateShortcut "$DESKTOP\${APP}.lnk" "$INSTDIR\Pedidos.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "${APP}"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\Pedidos.exe"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
  IfSilent 0 +2
    Exec '"$INSTDIR\Pedidos.exe"'
SectionEnd

Section "Uninstall"
  Delete "$INSTDIR\Pedidos.exe"
  Delete "$INSTDIR\Desinstalar.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\${APP}\${APP}.lnk"
  Delete "$SMPROGRAMS\${APP}\Desinstalar.lnk"
  RMDir "$SMPROGRAMS\${APP}"
  Delete "$DESKTOP\${APP}.lnk"
  ; Dirección guardada y datos del visor
  RMDir /r "$LOCALAPPDATA\PedidosCliente"
  DeleteRegKey HKCU "${KEY}"
SectionEnd
