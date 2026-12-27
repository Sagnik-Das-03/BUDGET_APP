; The Windows setup file, made with Inno Setup from what installer/build.py
; puts together. For this Windows user only, so it never asks for an administrator.
;   ISCC /DVersion=1.61 installer\budget-tracker.iss
#ifndef Version
  #define Version "0.0"
#endif

[Setup]
; Never change AppId: it is how a newer setup finds and updates this one.
AppId={{6D0C2C1E-5B1B-4E5F-9A54-2D8A3F0B7C41}
AppName=Budget Tracker
AppVersion={#Version}
AppVerName=Budget Tracker {#Version}
AppPublisher=Sagnik Das
AppPublisherURL=https://github.com/Sagnik-Das-03/budget-tracker
DefaultDirName={localappdata}\Programs\Budget Tracker
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\frontend\public\favicon.ico
UninstallDisplayIcon={app}\budget-tracker.ico
OutputDir=out
OutputBaseFilename=BudgetTracker-Setup

[Tasks]
Name: startup; Description: "Start with Windows (in the background)"; Flags: unchecked
Name: desktopicon; Description: "Put a shortcut on the desktop"

[InstallDelete]
; An update leaves nothing of the old version behind. The data isn't here.
Type: filesandordirs; Name: "{app}\backend"
Type: filesandordirs; Name: "{app}\frontend"
Type: filesandordirs; Name: "{app}\python"

[Files]
Source: "out\app\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "..\frontend\public\favicon.ico"; DestDir: "{app}"; DestName: "budget-tracker.ico"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Budget Tracker"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m app.core.launcher"; WorkingDir: "{app}\backend"; IconFilename: "{app}\budget-tracker.ico"
Name: "{autodesktop}\Budget Tracker"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m app.core.launcher"; WorkingDir: "{app}\backend"; IconFilename: "{app}\budget-tracker.ico"; Tasks: desktopicon
Name: "{userstartup}\Budget Tracker"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m app.core.launcher start"; WorkingDir: "{app}\backend"; IconFilename: "{app}\budget-tracker.ico"; Tasks: startup

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m app.core.launcher"; WorkingDir: "{app}\backend"; Description: "Open Budget Tracker"; Flags: postinstall nowait skipifsilent
; Updated from inside the app (app/core/updater.py): its page waits for it to answer again.
Filename: "{app}\python\pythonw.exe"; Parameters: "-m app.core.launcher start"; WorkingDir: "{app}\backend"; Flags: nowait; Check: Reopen

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
; Removing it removes everything: its data too (an update never removes, so it keeps it).
Type: filesandordirs; Name: "{localappdata}\BudgetTracker"

[Messages]
; Windows' own "Are you sure?" before removing: say the data goes too.
ConfirmUninstall=Remove Budget Tracker and all its data?%n%nYour transactions, profiles and settings on this computer are deleted for good. A backup on another drive, and your Google Sheets, are not touched.

[Code]
function Reopen(): Boolean;
begin
  Result := WizardSilent() and (Pos('/REOPEN', Uppercase(GetCmdTail())) > 0);
end;

function StopApp(): Boolean;
var
  Code: Integer;
  Python: String;
begin
  Python := ExpandConstant('{app}\python\pythonw.exe');
  Result := not FileExists(Python);
  if not Result then
    Result := Exec(Python, '-m app.core.launcher stop', ExpandConstant('{app}\backend'), SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
end;

{ Before an update: let it send unsent changes and close, or its files are in use. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not StopApp() then
    Result := 'Budget Tracker is still running. In the app, choose Sync and close, then run this again.';
end;

function InitializeUninstall(): Boolean;
begin
  Result := StopApp();
  if not Result then
    SuppressibleMsgBox('Budget Tracker is still running. In the app, choose Sync and close, then try again.', mbError, MB_OK, IDOK);
end;

