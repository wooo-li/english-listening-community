[Setup]
AppId=CuckooCue.Server.Preview
AppName=CuckooCue Server Preview
AppVersion={#ServerVersion}
VersionInfoVersion={#FileVersion}
SetupIconFile=CuckooCue.ico
UninstallDisplayIcon={app}\Open.exe
DefaultDirName={autopf}\CuckooCue Preview
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputBaseFilename=CuckooCue-Server-Preview-{#ServerVersion}-x64
Compression=lzma2
[Files]
Source: "server.exe"; DestDir: "{app}"; Flags: ignoreversion
#ifdef AudioRuntime
Source: "ffmpeg.exe"; DestDir: "{app}"; Flags: ignoreversion
#endif
Source: "Service.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "Open.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "licenses\*"; DestDir: "{app}\licenses"
[Icons]
Name: "{commonprograms}\CuckooCue Server Preview"; Filename: "{app}\Open.exe"
[Run]
Filename: "{app}\Open.exe"; Flags: nowait runasoriginaluser skipifsilent
[Code]
procedure Checked(exeName, args: String);
var code: Integer;
begin
  if not Exec(ExpandConstant('{sys}\'+exeName), args, '', SW_HIDE, ewWaitUntilTerminated, code) or (code <> 0) then
    RaiseException('Service configuration failed / 服务配置失败');
end;

function Installed: Boolean;
begin
  Result := RegKeyExists(HKLM, 'SYSTEM\CurrentControlSet\Services\CuckooCuePreview');
end;

function NeedsServiceCleanup: Boolean;
begin
  { Setup evaluates this before saving the uninstall log. An existing
    service and its matching log already own the cleanup, even on 5.1
    where the entries had no RunOnceId. Preserve other logged files. }
  Result := (not Installed) or
    (not FileExists(ChangeFileExt(ExpandConstant('{uninstallexe}'), '.dat')));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var code: Integer;
begin
  Result := '';
  if Installed then begin
    if not Exec(ExpandConstant('{app}\server.exe'),
        '--check-reinstall "'+ExpandConstant('{commonappdata}\CuckooCue Preview')+'" {#ServerVersion} {#Anchor} 1',
        '', SW_HIDE, ewWaitUntilTerminated, code) or (code <> 0) then begin
      Result := 'Incompatible installation or pending update. / 版本不兼容或有未完成的升级。';
      exit;
    end;
    Exec(ExpandConstant('{sys}\net.exe'), 'stop CuckooCuePreview', '', SW_HIDE, ewWaitUntilTerminated, code);
  end else if DirExists(ExpandConstant('{commonappdata}\CuckooCue Preview')) then
    Result := 'Existing preview data. Verify and restore it before reinstalling. / 发现已有预览数据，请先核对并恢复。';
end;

procedure CurStepChanged(step: TSetupStep);
var data, endpoint: String;
begin
  if step <> ssPostInstall then exit;
  data := ExpandConstant('{commonappdata}\CuckooCue Preview');
  if not Installed then begin
    Checked('sc.exe', 'create CuckooCuePreview binPath= "\"'+ExpandConstant('{app}\Service.exe')+'\"" start= auto obj= "NT SERVICE\CuckooCuePreview" DisplayName= "CuckooCue Server Preview"');
    Checked('sc.exe', 'sidtype CuckooCuePreview unrestricted');
    if not CreateDir(data) then RaiseException('Cannot create private state directory');
    Checked('icacls.exe','"'+data+'" /inheritance:r /grant:r *S-1-5-18:(OI)(CI)F *S-1-5-32-544:(OI)(CI)F "NT SERVICE\CuckooCuePreview:(OI)(CI)M"');
  end;
  endpoint := ExpandConstant('{commonappdata}\CuckooCue Preview Public');
  if not DirExists(endpoint) then begin
    if not CreateDir(endpoint) then RaiseException('Cannot create endpoint directory');
  end;
  Checked('icacls.exe','"'+endpoint+'" /inheritance:r /grant:r *S-1-5-18:(OI)(CI)F *S-1-5-32-544:(OI)(CI)F *S-1-5-32-545:(OI)(CI)RX "NT SERVICE\CuckooCuePreview:(OI)(CI)M"');
  Checked('sc.exe','failure CuckooCuePreview reset= 3600 actions= restart/10000/restart/30000/none/0');
  Checked('sc.exe','start CuckooCuePreview');
end;

[UninstallRun]
Filename: "{sys}\net.exe"; Parameters: "stop CuckooCuePreview"; RunOnceId: "CuckooCue.stopService"; Check: NeedsServiceCleanup; Flags: runhidden waituntilterminated
Filename: "{sys}\sc.exe"; Parameters: "delete CuckooCuePreview"; RunOnceId: "CuckooCue.deleteService"; Check: NeedsServiceCleanup; Flags: runhidden waituntilterminated
