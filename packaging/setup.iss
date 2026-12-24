; Inno Setup script: builds PML-CPO-Setup.exe (the one file CD runs).
; Build (Windows, after PyInstaller):  "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\setup.iss
; Installs per user (no administrator password needed). Start menu and Desktop icons.

#define MyAppName "PML CPO"
#ifndef MyAppVersion
  #define MyAppVersion "0.0"
#endif
#define MyAppExe "PML CPO.exe"

[Setup]
AppId={{6C1F3B8E-2D4A-4C7B-9E21-0A1B2C3D4E5F}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=PML-CPO-Setup
SetupIconFile=..\assets\app.ico
UninstallDisplayIcon={app}\{#MyAppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a Desktop icon"; GroupDescription: "Icons:"

[Files]
Source: "..\dist\PML CPO\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Start {#MyAppName}"; Flags: nowait postinstall skipifsilent
; in-app "Update now": silent install, then start the app again
Filename: "{app}\{#MyAppExe}"; Flags: nowait; Check: WantsRelaunch

[Code]
function WantsRelaunch: Boolean;
begin
  Result := ExpandConstant('{param:relaunch|0}') = '1';
end;
