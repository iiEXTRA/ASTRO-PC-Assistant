; ASTRO AI installer (Inno Setup 6). Per user: no admin rights needed.
; Built by tools/build_release.py
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Repo
  #define Repo ""
#endif

[Setup]
AppId={{6B0E5B0C-6C1D-4E0B-9C55-A57B0A1F0C11}
AppName=ASTRO AI
AppVersion={#AppVersion}
AppPublisher=ASTRO AI
#if Repo != ""
AppPublisherURL=https://github.com/{#Repo}
AppSupportURL=https://github.com/{#Repo}/issues
#endif
DefaultDirName={localappdata}\Programs\ASTRO AI
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\dist
OutputBaseFilename=ASTRO-AI-Setup-{#AppVersion}
SetupIconFile=..\astro_ai\ui\assets\app-icon.ico
UninstallDisplayIcon={app}\astro_ai\ui\assets\app-icon.ico
UninstallDisplayName=ASTRO AI
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
LZMANumBlockThreads=8
LZMAUseSeparateProcess=yes
AppMutex=Global\ASTRO_AI_single_instance
CloseApplications=no

[Languages]
Name: "ar"; MessagesFile: "compiler:Languages\Arabic.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
ar.Autostart=شغّل أسترو مع ويندوز
en.Autostart=Start ASTRO with Windows
ar.RemoveData=تبي تحذف إعداداتك ونموذج الصوت بعد؟
en.RemoveData=Also delete your settings and the downloaded speech model?

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"
Name: "autostart"; Description: "{cm:Autostart}"; Flags: unchecked

[InstallDelete]
; an update must not leave files of the old version behind
Type: filesandordirs; Name: "{app}\astro_ai"
Type: filesandordirs; Name: "{app}\python"

[Files]
Source: "..\build\app\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\ASTRO AI"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m astro_ai"; WorkingDir: "{app}"; IconFilename: "{app}\astro_ai\ui\assets\app-icon.ico"; AppUserModelID: "ASTRO.AI.Desktop"
Name: "{autodesktop}\ASTRO AI"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m astro_ai"; WorkingDir: "{app}"; IconFilename: "{app}\astro_ai\ui\assets\app-icon.ico"; AppUserModelID: "ASTRO.AI.Desktop"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "ASTRO AI"; ValueData: """{app}\python\pythonw.exe"" -m astro_ai --background"; Tasks: autostart; Check: not IsUpdate

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m astro_ai"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,ASTRO AI}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\python\pythonw.exe"; Parameters: "-m astro_ai"; WorkingDir: "{app}"; Flags: nowait; Check: IsUpdate

[Code]
function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:ASTROUPDATE|0}') = '1';
end;

function InitializeSetup: Boolean;
var i: Integer;
begin
  // started by ASTRO itself: give it a moment to close
  if IsUpdate then
    for i := 1 to 40 do
      if CheckForMutexes('Global\ASTRO_AI_single_instance') then Sleep(250) else Break;
  Result := True;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var Code: Integer;
begin
  if Step = usUninstall then
  begin
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'ASTRO AI');
    if DirExists(ExpandConstant('{commonpf64}\ASTRO AI Lighting')) and not UninstallSilent then
      ShellExec('runas', ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
        '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "' + ExpandConstant('{app}') + '\engine\setup_lighting.ps1" -Remove',
        '', SW_HIDE, ewWaitUntilTerminated, Code);
    if DirExists(ExpandConstant('{userappdata}\ASTRO AI')) and not UninstallSilent then
      if MsgBox(CustomMessage('RemoveData'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(ExpandConstant('{userappdata}\ASTRO AI'), True, True, True);
  end;
end;
