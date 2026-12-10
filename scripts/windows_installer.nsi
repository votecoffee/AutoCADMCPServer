Unicode true
!include "MUI2.nsh"
!include "x64.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"

Var TestMode

Name "AutoCAD MCP Server ${VERSION}"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\AutoCADMCPServer\${VERSION}"
RequestExecutionLevel user
SetCompressor /SOLID lzma
ShowInstDetails show
ShowUninstDetails show
Icon "${PAYLOAD}\Source\assets\autocad.ico"
UninstallIcon "${PAYLOAD}\Source\assets\autocad.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\AutoCADMCPServer.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Open AutoCAD MCP Server Drawing Review"
!define MUI_FINISHPAGE_RUN_NOTCHECKED
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${PAYLOAD}\Source\LICENSE"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onVerifyInstDir
  IfFileExists "$INSTDIR\bundle.json" valid
  IfFileExists "$INSTDIR\*.*" occupied valid
  occupied:
    Abort
  valid:
FunctionEnd

Function .onInit
  StrCpy $TestMode "0"
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/TESTMODE" $R1
  ${IfNot} ${Errors}
    StrCpy $TestMode "1"
  ${EndIf}
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "This release requires 64-bit Windows 10 or later."
    Abort
  ${EndIf}
FunctionEnd

Section "Application"
  SetOutPath "$INSTDIR"
  File /r "${PAYLOAD}\*.*"
  ${If} $TestMode == "1"
    nsExec::ExecToLog '"$INSTDIR\Service\Python\python.exe" -I -S -B "$INSTDIR\Source\scripts\windows_install.py" --root "$INSTDIR" --skip-plugin --data-root "$INSTDIR\TestData"'
  ${Else}
    nsExec::ExecToLog '"$INSTDIR\Service\Python\python.exe" -I -S -B "$INSTDIR\Source\scripts\windows_install.py" --root "$INSTDIR"'
  ${EndIf}
  Pop $0
  ${If} $0 != 0
    MessageBox MB_ICONSTOP "Runtime verification did not complete. Installer files have been retained for inspection."
    Abort
  ${EndIf}
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  ${If} $TestMode == "1"
    FileOpen $0 "$INSTDIR\TestMode.flag" w
    FileWrite $0 "Isolated release acceptance"
    FileClose $0
    Goto done
  ${EndIf}
  CreateDirectory "$SMPROGRAMS\AutoCAD MCP Server\${VERSION}"
  CreateShortcut "$SMPROGRAMS\AutoCAD MCP Server\${VERSION}\Drawing Review.lnk" "$INSTDIR\AutoCADMCPServer.exe"
  CreateShortcut "$SMPROGRAMS\AutoCAD MCP Server\${VERSION}\Sample extraction pipeline.lnk" "$SYSDIR\cmd.exe" '/K ""$INSTDIR\AutoCADMCPServer.cmd" demo"' "$INSTDIR\Source\assets\autocad.ico"
  CreateShortcut "$SMPROGRAMS\AutoCAD MCP Server\${VERSION}\Uninstall.lnk" "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AutoCADMCPServer-${VERSION}" "DisplayName" "AutoCAD MCP Server ${VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AutoCADMCPServer-${VERSION}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AutoCADMCPServer-${VERSION}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AutoCADMCPServer-${VERSION}" "Publisher" "votecoffee"
  done:
SectionEnd

Section "Uninstall"
  IfFileExists "$INSTDIR\TestMode.flag" test_uninstall normal_uninstall
  test_uninstall:
    StrCpy $TestMode "1"
    Delete "$INSTDIR\TestMode.flag"
    Goto remove_files
  normal_uninstall:
    StrCpy $TestMode "0"
  remove_files:
  Delete "$INSTDIR\AutoCADMCPServer.exe"
  Delete "$INSTDIR\AutoCADMCPServer.cmd"
  Delete "$INSTDIR\bundle.json"
  Delete "$INSTDIR\App.whl"
  RMDir /r "$INSTDIR\Service"
  RMDir /r "$INSTDIR\Source"
  RMDir /r "$INSTDIR\Samples"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  ${If} $TestMode == "1"
    Goto uninstall_done
  ${EndIf}
  Delete "$SMPROGRAMS\AutoCAD MCP Server\${VERSION}\Sample extraction pipeline.lnk"
  Delete "$SMPROGRAMS\AutoCAD MCP Server\${VERSION}\Drawing Review.lnk"
  Delete "$SMPROGRAMS\AutoCAD MCP Server\${VERSION}\Uninstall.lnk"
  RMDir "$SMPROGRAMS\AutoCAD MCP Server\${VERSION}"
  RMDir "$SMPROGRAMS\AutoCAD MCP Server"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AutoCADMCPServer-${VERSION}"
  uninstall_done:
SectionEnd
