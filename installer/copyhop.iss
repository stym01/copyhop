; Inno Setup. Run through scripts/build-windows.ps1, which passes AppVersion.
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
[Setup]
AppId={{6E0C2B0B-6B7E-4E0D-9C1B-7C6B9A0E5D11}
AppName=CopyHop
AppVersion={#AppVersion}
AppPublisher=stym01
AppPublisherURL=https://github.com/stym01/copyhop
AppSupportURL=https://github.com/stym01/copyhop/issues
DefaultDirName={autopf}\CopyHop
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableWelcomePage=yes
; One admin prompt: needed once for the firewall rule that lets the phone reach the PC
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\dist
OutputBaseFilename=CopyHop-Setup
SetupIconFile=..\pc\copyhop.ico
UninstallDisplayIcon={app}\CopyHop.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Files]
Source: "..\dist\CopyHop\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\CopyHop"; Filename: "{app}\CopyHop.exe"

[Run]
; Only devices on the same local network, and only to this program
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""CopyHop"""; Flags: runhidden
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""CopyHop"" dir=in action=allow program=""{app}\CopyHop.exe"" remoteip=localsubnet profile=any"; Flags: runhidden
Filename: "{app}\CopyHop.exe"; Description: "Open CopyHop and connect your phone"; Flags: postinstall nowait runasoriginaluser skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/f /t /im CopyHop.exe"; Flags: runhidden; RunOnceId: "stop"
Filename: "{app}\CopyHop.exe"; Parameters: "--cleanup"; Flags: runhidden waituntilterminated; RunOnceId: "cleanup"
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""CopyHop"""; Flags: runhidden; RunOnceId: "firewall"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var R: Integer;
begin
  { an update replaces files that a running copy holds open }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/f /t /im CopyHop.exe', '', SW_HIDE, ewWaitUntilTerminated, R);
  Result := '';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var Data: String;
begin
  if Step = usPostUninstall then begin
    Data := ExpandConstant('{localappdata}\CopyHop');
    if DirExists(Data) and (not UninstallSilent) then
      if MsgBox('Also delete your clipboard history and pairing from this PC?' + #13#10 + 'Files in Downloads\CopyHop are kept either way.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(Data, True, True, True);
  end;
end;
