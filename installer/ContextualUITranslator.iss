; Inno Setup 6 script: per-user install (no administrator rights), Start-menu entry, optional autostart.
; Build:  python scripts/build_installer.py          (needs dist/ContextualUITranslator.exe and ISCC.exe on PATH)
; Tesseract is NOT bundled by default: the wizard offers to open the download page when it is missing.
#define AppName "Contextual UI Screen Translator"
#define AppExe "ContextualUITranslator.exe"
#ifndef AppVersion
  #define AppVersion "3.0.0"
#endif

[Setup]
AppId={{6E0B5B54-6C0E-4F0B-9C6E-3B6B5C0E7A11}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Contextual UI Screen Translator
DefaultDirName={localappdata}\Programs\ContextualUITranslator
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=ContextualUITranslator-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#AppExe}
ArchitecturesInstallIn64BitMode=x64compatible
; Code signing: set SignTool in the compiler options (e.g. /Ssigntool=...) and add "SignTool=signtool" here.
; An unsigned installer triggers SmartScreen; see docs/INSTALLER.md.

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "vietnamese"; MessagesFile: "compiler:Languages\Vietnamese.isl"

[Tasks]
Name: "autostart"; Description: "Start with Windows"; Flags: unchecked
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "ContextualUITranslator"; \
  ValueData: """{app}\{#AppExe}"" --autostart"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent

[Code]
function TesseractInstalled(): Boolean;
begin
  Result := FileExists(ExpandConstant('{commonpf}\Tesseract-OCR\tesseract.exe')) or
            FileExists(ExpandConstant('{commonpf32}\Tesseract-OCR\tesseract.exe'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ErrorCode: Integer;
begin
  if (CurStep = ssPostInstall) and (not TesseractInstalled()) then
    if MsgBox('Tesseract OCR was not found. The app needs it to read text from the screen.' + #13#10 +
              'Open the download page now?', mbInformation, MB_YESNO) = IDYES then
      ShellExec('open', 'https://github.com/UB-Mannheim/tesseract/wiki', '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
end;
