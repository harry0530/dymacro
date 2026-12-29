Unicode True
!include "MUI2.nsh"

Name "Macro Maker"
OutFile "dist\MacroMaker_Setup_v16.exe"
InstallDir "$LOCALAPPDATA\Programs\MacroMaker"
InstallDirRegKey HKCU "Software\MacroMaker" "Install_Dir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
VIProductVersion "1.0.16.0"
VIAddVersionKey "ProductName" "Macro Maker"
VIAddVersionKey "FileDescription" "Macro Maker installer"
VIAddVersionKey "FileVersion" "1.0.16.0"
VIAddVersionKey "LegalCopyright" "Copyright (C) 2026"

!define MUI_ABORTWARNING
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_UNPAGE_FINISH
!insertmacro MUI_LANGUAGE "Korean"

Section "Macro Maker" SEC_MAIN
  SectionIn RO
  SetOutPath "$INSTDIR"
  File "/oname=MacroMaker.exe" "dist\MacroMaker_v16.exe"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\MacroMaker" "Install_Dir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MacroMaker" "DisplayName" "Macro Maker"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MacroMaker" "DisplayVersion" "1.0.16"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MacroMaker" "Publisher" "Macro Maker"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MacroMaker" "DisplayIcon" "$INSTDIR\MacroMaker.exe"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MacroMaker" "UninstallString" "$\"$INSTDIR\Uninstall.exe$\""
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MacroMaker" "NoModify" 1
  WriteRegDWORD HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MacroMaker" "NoRepair" 1
  CreateDirectory "$SMPROGRAMS\Macro Maker"
  CreateShortCut "$SMPROGRAMS\Macro Maker\Macro Maker.lnk" "$INSTDIR\MacroMaker.exe"
  CreateShortCut "$SMPROGRAMS\Macro Maker\제거.lnk" "$INSTDIR\Uninstall.exe"
SectionEnd

Section /o "바탕 화면 바로가기" SEC_DESKTOP
  CreateShortCut "$DESKTOP\Macro Maker.lnk" "$INSTDIR\MacroMaker.exe"
SectionEnd

Section "Uninstall"
  Delete "$DESKTOP\Macro Maker.lnk"
  Delete "$SMPROGRAMS\Macro Maker\Macro Maker.lnk"
  Delete "$SMPROGRAMS\Macro Maker\제거.lnk"
  RMDir "$SMPROGRAMS\Macro Maker"
  Delete "$INSTDIR\MacroMaker.exe"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\MacroMaker"
  DeleteRegKey HKCU "Software\MacroMaker"
SectionEnd
