; Inno Setup 6 one-click Windows installer for Melee Tuner
; Automatically checks for ViGEmBus and installs it silently if missing, so clean Windows PCs
; require zero Python, zero command-line steps, and zero manual driver downloads.

#ifndef AppVersion
  #define AppVersion "0.2.0"
#endif

#define AppName "Melee Tuner"
#define AppExeName "MeleeTuner.exe"
#define ViGEmExe "ViGEmBus_1.22.0_x64_x86_arm64.exe"

[Setup]
AppId={{7D654E2A-4B28-4C32-B4B9-2C8E91F0C94A}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Melee Tuner
AppPublisherURL=https://github.com/iAngga/melee-controller-fixxer
AppSupportURL=https://github.com/iAngga/melee-controller-fixxer/issues
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=MeleeTuner-Setup
SetupIconFile=..\build\app.ico
UninstallDisplayIcon={app}\{#AppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
AppMutex=MeleeControllerTuner.SingleInstance
CloseApplications=yes
RestartApplications=no
UsedUserAreasWarning=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Additional shortcuts:"
Name: "autostart"; Description: "Start Melee Tuner minimized when Windows starts"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "..\dist\MeleeTuner\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
#ifexist "..\dist_deps\ViGEmBus_1.22.0_x64_x86_arm64.exe"
Source: "..\dist_deps\{#ViGEmExe}"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsViGEmBus
#endif

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "MeleeTuner"; ValueData: """{app}\{#AppExeName}"" --tray"; Flags: uninsdeletevalue; Tasks: autostart

[Run]
#ifexist "..\dist_deps\ViGEmBus_1.22.0_x64_x86_arm64.exe"
Filename: "{tmp}\{#ViGEmExe}"; Parameters: "/exenoui /qn /norestart"; StatusMsg: "Installing virtual controller driver (ViGEmBus)..."; Flags: waituntilterminated runhidden; Check: NeedsViGEmBus
#endif
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
function NeedsViGEmBus: Boolean;
var
  VerMS, VerLS: Cardinal;
  SysPath: String;
begin
  SysPath := ExpandConstant('{sys}\drivers\ViGEmBus.sys');
  if not RegKeyExists(HKEY_LOCAL_MACHINE, 'SYSTEM\CurrentControlSet\Services\ViGEmBus') then
  begin
    Result := True;
    Exit;
  end;
  // Upgrade old/broken pre-1.22 ViGEmBus drivers (e.g. v1.17 without PnP bus)
  if GetVersionNumbers(SysPath, VerMS, VerLS) then
    Result := (VerMS < $00010016)
  else
    Result := True;
end;
