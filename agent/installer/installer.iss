; Inno Setup script for GuardianX Stage 1 Client (Decisions 6, 7).
; PrivilegesRequired=lowest for standard per-user installation without UAC elevation.
; Unsigned binary disclosed per Decision 7.

#define MyAppName "GuardianX"
; Release-candidate identity (PD-3, 2026-10-15): the first candidate is 0.3.0-rc.1. It is deliberately NOT 0.2.0, the
; version of the stale installers in dist/, the repository root and VM_FILES/, which must never be installed or cited.
; 2026-10-18: 0.3.0-rc.2 = rc.1 + the OB-10 development-marker fix (UI defect found by the 2026-10-17 host smoke test). rc.1 is kept as-is.
; 2026-10-19: 0.3.0-rc.3 = rc.2 + the approved UI redesign, the scroll-measurement correction (raw wheel deltas), and the readable,
; two-decimal local database with its versioned migration. rc.1 and rc.2 are kept as-is.
; 2026-10-22: 0.3.0-rc.4 = Build 4 + the 2026-10-21 security remediation (sealed local storage, signed program manifest,
; class-at-the-hook keyboard capture, consent-before-access, withdrawal, sanitised logs). Internal development build only.
; 2026-10-23: 0.3.0-rc.5 = rc.4 + the owner-directed restoration of the three password conditions and the three recovery
; questions (shared credential rules, agreement v7). The new version also gives the installer a file name no earlier build
; used. Internal development build only; rc.4 builds 1-3 are kept as-is.
#define MyAppVersion "0.3.0-rc.5"
; Windows file/product versions are four 16-bit numbers and cannot hold "-rc.1". Mapping:
;   0.3.0-rc.N -> 0.3.0.N (N = 1..999)      0.3.0 (final) -> 0.3.0.1000
; so the final release sorts above every candidate, as SemVer requires of a pre-release.
#define MyAppNumericVersion "0.3.0.5"
; Every candidate has its own folder, so nothing is built into or read from the stale dist/ or VM_FILES/.
; PyInstaller is run with --distpath release\<version>\app and --workpath release\<version>\work (BUILD_LOG records it).
; 2026-10-20: ISCC /DReleaseDir="<folder>" builds into and from another folder; the default below is unchanged. Used for
; rc.3 build 4, so that build 3's folder (an immutable historical artifact) is neither read nor written.
#ifndef ReleaseDir
#define ReleaseDir "..\..\release\" + MyAppVersion
#endif
#define MyAppPublisher "Egyptian Chinese University"
#define MyAppExeName "GuardianX.exe"
; Must stay identical to INSTALL_ID_FILENAME in agent/src/platform/install_id.py.
#define InstallIdFile "install_id.txt"

[Setup]
AppId={{B5B8E6A2-15A8-4F16-8975-4089A083D9E2}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
; Lowest privileges installs per-user into %LOCALAPPDATA% without requiring admin rights (Decision 6)
PrivilegesRequired=lowest
OutputDir={#ReleaseDir}\installer
OutputBaseFilename=GuardianX_Setup_v{#MyAppVersion}
VersionInfoVersion={#MyAppNumericVersion}
VersionInfoProductVersion={#MyAppNumericVersion}
VersionInfoTextVersion={#MyAppVersion}
VersionInfoProductTextVersion={#MyAppVersion}
; The installer file itself says what the executable inside says (rc.3): it still contains the development enrollment stub.
; Inno Setup stores this in a 60-character field and cuts anything longer (a first rc.3 build lost "not for participants"),
; so the text must stay within 60 characters.
VersionInfoDescription=GuardianX Setup - internal RC, not for participants
; GuardianX.exe is x64 only; refuse a machine that cannot run it rather than install something that will not start.
ArchitecturesAllowed=x64compatible
; The redesign's app icon (owner request 2026-11-17: the new logo on the desktop shortcut); the shortcuts use the exe's icon.
SetupIconFile=guardianx_app.ico
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayIcon={app}\{#MyAppExeName}
; Setup and Uninstall refuse to proceed while the GuardianX agent is running (OI-20): the
; agent holds this named mutex for its whole life (agent/src/platform/single_instance.py,
; AGENT_MUTEX_NAME -- the two names must stay identical; agent/tests/test_installer_script.py
; checks it). Without it, the 2026-10-08 VM run uninstalled successfully while seven agents
; kept running, and an agent with an active session would have kept collecting after the
; participant had uninstalled it.
AppMutex=GuardianX_Agent

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; 2026-10-22 (finding N5, found by comparing the Build 4 and rc.4 program folders): Setup never deletes files an older
; build left behind, and the launch check refuses to start when it finds a program file (.exe/.dll/.pyd) that the
; signed manifest does not list. Installed over Build 4 in the same folder, rc.4 would have found Build 4's
; _ssl.pyd, libssl-3.dll and one Pillow module in _internal and would never have started. So every install clears
; the old _internal folder first. Nothing of the participant's lives here: the data is in ~\.guardianx, the
; installation marker is in {app} itself and is written after this step.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
; Install all files from the PyInstaller onedir distribution of THIS candidate
Source: "{#ReleaseDir}\app\GuardianX\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; IconFilename deliberately points at the exe, not at a bundled icon.ico. PyInstaller 6
; places `datas` under {app}\_internal\, so "{app}\agent\installer\icon.ico" names a path
; that does not exist after installation and the shortcut falls back to a generic icon --
; which is exactly the Directive's "a missing or generic icon looks unfinished" trap. The
; exe carries the same multi-resolution icon embedded by guardianx.spec, so pointing at it
; cannot go stale.
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; The installation marker written by CurStepChanged below. It is created by [Code] and
; not by [Files], so Inno does not know to remove it -- and a leftover file would also
; stop {app} itself from being deleted. Removing it is what makes a later reinstall
; look like a different installation (see the comment on the marker below).
Type: files; Name: "{app}\{#InstallIdFile}"

[Code]
// A fresh identifier for THIS installation (NEW-A5, decisions D8/D9, 2026-10-08).
//
// [Superseded 2026-10-21, finding N1 / Policy P05: uninstall now OFFERS to delete ~\.guardianx -- see
// OfferDataDeletion below. Declining keeps the folder, which is when the binding described here matters.]
// Uninstall used to leave ~\.guardianx alone: it holds epochs collected under a
// consent that was valid at the time, and the study is entitled to them. The problem
// proved on the VM on 2026-10-08 was the consequence -- uninstall, reinstall, and the
// agent read `enrollment=dev-stub` out of the surviving buffer and offered Start
// Session having shown no consent at all. So consent validity is bound to the
// installation instead of to the data:
//
//     PARTICIPANT DATA PERSISTENCE <> CONSENT VALIDITY
//
// Every run of Setup writes a new value here. The agent stores the value that was
// current when the participant agreed (agent/src/consent_gate.py) and compares the two
// at startup, so a reinstalled -- or upgraded -- GuardianX cannot inherit a consent
// given to the installation before it, and asks again. Note that this makes an in-place
// upgrade re-ask as well; that is intended, since a new build may also carry a revised
// agreement.
//
// Why not have the uninstaller revoke consent: an uninstaller can be killed, and a
// program folder can be deleted by hand. Either leaves the revoke step unrun, and a
// missed revoke step fails OPEN -- it would keep collecting. Deriving the answer from
// what is present fails CLOSED without needing the uninstaller to succeed at all.
//
// The value is neither a secret nor an identity: it says nothing about the machine or
// the participant, only "this is a different installation than the one that consented".
// {tmp} is the per-run temporary folder Inno creates for this Setup, so its name
// distinguishes two installs made within the same second. The file name must stay
// identical to INSTALL_ID_FILENAME in agent/src/platform/install_id.py;
// agent/tests/test_installer_script.py reads both and fails if they drift.
procedure CurStepChanged(CurStep: TSetupStep);
var
  MarkerPath: String;
  MarkerValue: String;
begin
  if CurStep = ssPostInstall then
  begin
    MarkerPath := ExpandConstant('{app}\{#InstallIdFile}');
    MarkerValue := GetDateTimeString('yyyymmddhhnnss', #0, #0) + '-' +
      ExtractFileName(ExpandConstant('{tmp}'));
    if not SaveStringToFile(MarkerPath, MarkerValue, False) then
    begin
      Log('GuardianX: could not write the installation marker ' + MarkerPath);
      // The blank line is built with Chr() rather than #13#10: a line that STARTS
      // with '#' is read by Inno's preprocessor as a directive, and `#13` is not
      // one -- it aborted the compile with "Unknown preprocessor directive".
      MsgBox('GuardianX was installed, but Setup could not finish marking this ' +
        'installation. GuardianX will ask you to install it again when you start it.' +
        Chr(13) + Chr(10) + Chr(13) + Chr(10) +
        'Please tell the study team if this keeps happening.', mbError, MB_OK);
    end;
  end;
end;

// The HKCU Run value "GuardianX" belongs to the application: it is written only when the
// participant chooses to start GuardianX with Windows (per-user, never HKLM, never
// elevation). Setup must never write it, and uninstall must remove it, or Windows keeps
// trying to start a deleted exe at every login and the participant cannot find why.
//
// This used to be a [Registry] entry (ValueType: string; ValueData: ""; Flags:
// dontcreatekey uninsdeletevalue), whose comment claimed Setup never created the value.
// It did, on every install: Inno's own help says dontcreatekey only applies "if the key
// did not already exist", and HKCU Run always exists. VM run 1 (2026-10-08) found the empty
// value, and a reinstall would have silently overwritten a participant's startup choice
// (OI-19). Deleting the value explicitly here leaves Setup nothing to write.
// Security remediation 2026-10-21 (finding N1; Policy P05 "Uninstalling the agent SHALL offer to delete the
// participant's data. Every deletion SHALL reach the database, its backups, logs ..."; "every disposal SHALL be
// logged"). After the program is removed, the uninstaller offers to delete this Windows account's GuardianX data
// folder -- the buffer, every pre-update backup next to it, the log and its rotated files all live in that one
// folder, so deleting the folder reaches all of them on this computer.
//   - Interactive uninstall: a Yes/No question whose DEFAULT is No (nothing is deleted by pressing Enter).
//   - Silent uninstall: nothing can be asked, so the folder is deleted only when /DELETEDATA=yes is passed;
//     otherwise it is kept and the uninstall log says the offer could not be made.
//   - The result is checked (the folder must be gone) and a disposal record is appended to
//     {localappdata}\GuardianX\disposal-log.txt, outside the deleted folder: date, time and outcome only, no
//     path, no user name, no data.
// Limits stated plainly: this is ordinary file deletion, not secure deletion -- crypto-shredding becomes possible
// only once the data is encrypted (finding N4, owner decision O-7); copies held anywhere else are not reached.
// The participant-facing wording below is a DRAFT awaiting owner/study-team approval (O-5, C14). Verified only by
// the installed-build test on a dedicated account or VM (P17, owner decision O-2); not run on any everyday account.
const
  GX_DATA_FOLDER = '.guardianx';

procedure RecordDisposal(Outcome: String);
var
  LogDir: String;
begin
  LogDir := ExpandConstant('{localappdata}\GuardianX');
  if not DirExists(LogDir) then
    ForceDirectories(LogDir);
  SaveStringToFile(LogDir + '\disposal-log.txt',
    GetDateTimeString('yyyy-mm-dd"T"hh:nn:ss', '-', ':') + '  GuardianX uninstall: participant data folder ' +
    Outcome + Chr(13) + Chr(10), True);
end;

procedure OfferDataDeletion();
var
  DataDir: String;
  Wanted: Boolean;
begin
  DataDir := AddBackslash(GetEnv('USERPROFILE')) + GX_DATA_FOLDER;
  if (GetEnv('USERPROFILE') = '') or (not DirExists(DataDir)) then
  begin
    Log('GuardianX: no data folder for this account; nothing to offer');
    exit;
  end;
  if UninstallSilent then
  begin
    Wanted := CompareText(ExpandConstant('{param:DELETEDATA|no}'), 'yes') = 0;
    if not Wanted then
    begin
      Log('GuardianX: silent uninstall without /DELETEDATA=yes; the data folder was kept and deletion could not be offered');
      RecordDisposal('kept (silent uninstall, deletion not requested)');
      exit;
    end;
  end
  else
    Wanted := MsgBox('Do you also want to delete the GuardianX data saved for this Windows account?' +
      Chr(13) + Chr(10) + Chr(13) + Chr(10) +
      'This deletes the saved summaries, the backup copies made before updates and the GuardianX log from ' +
      'this computer. It cannot be undone.' + Chr(13) + Chr(10) + Chr(13) + Chr(10) +
      'Choose No to keep them.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
  if not Wanted then
  begin
    RecordDisposal('kept (the participant chose No)');
    exit;
  end;
  DelTree(DataDir, True, True, True);
  if DirExists(DataDir) then
  begin
    Log('GuardianX: the data folder could not be deleted completely');
    RecordDisposal('NOT fully deleted (some files could not be removed)');
    if not UninstallSilent then
      MsgBox('GuardianX could not delete all of its data. Please close any program that may be using it and ' +
        'try again, or contact the Tech Support Team.', mbError, MB_OK);
  end
  else
    RecordDisposal('deleted');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'GuardianX');
  if CurUninstallStep = usPostUninstall then
    OfferDataDeletion();
end;
