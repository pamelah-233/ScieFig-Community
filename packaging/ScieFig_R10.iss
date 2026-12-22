#ifndef DistDir
  #define DistDir "dist\r10\ScieFig_R10"
#endif

#ifndef OutputDir
  #define OutputDir "dist\r10"
#endif

#ifndef AppVersionValue
  #define AppVersionValue "1.2.3"
#endif

#ifndef IconFile
  #define IconFile "..\resources\icons\sciefig_app_icon.ico"
#endif

#ifdef VersionedExecutable
  #define ScieFigExecutableName "ScieFig_" + AppVersionValue + ".exe"
#else
  #define ScieFigExecutableName "ScieFig_R10.exe"
#endif

#ifdef DevelopmentBuild
  #define ScieFigName "ScieFig Dev"
#else
  #define ScieFigName "ScieFig"
#endif


[Setup]
#ifdef DevelopmentBuild
AppId={{8B754FA0-AA9C-48CB-9315-D5D71139640B}
#else
AppId={{0C73A76E-0E1D-49D2-A2D1-9809DE8926BE}
#endif
AppName={#ScieFigName}
AppVersion={#AppVersionValue}
AppPublisher=ScieFig
LicenseFile=..\LICENSE
DefaultDirName={autopf}\{#ScieFigName}
DefaultGroupName={#ScieFigName}
DisableProgramGroupPage=yes
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
OutputDir={#OutputDir}
OutputBaseFilename=ScieFig_{#AppVersionValue}_Windows_Setup
Compression=lzma2/ultra64
LZMANumBlockThreads=2
LZMAUseSeparateProcess=yes
SolidCompression=yes
WizardStyle=modern
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\{#ScieFigExecutableName}
#ifndef DevelopmentBuild
ChangesAssociations=yes
#endif

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
#include FilesList
#ifdef VersionedExecutable
; Update the old path on upgrades so existing shortcuts and file associations still launch the current version.
Source: "{#DistDir}\ScieFig_R10.exe"; DestDir: "{app}"; Attribs: hidden; Flags: ignoreversion onlyifdestfileexists
#endif

[Icons]
Name: "{autoprograms}\{#ScieFigName}"; Filename: "{app}\{#ScieFigExecutableName}"
Name: "{autoprograms}\{#ScieFigName} Getting Started"; Filename: "{app}\_internal\resources\Getting_Started.txt"
Name: "{autodesktop}\{#ScieFigName}"; Filename: "{app}\{#ScieFigExecutableName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#ScieFigExecutableName}"; Description: "Launch ScieFig"; Flags: nowait postinstall skipifsilent

#ifndef DevelopmentBuild
[Registry]
Root: HKA; Subkey: "Software\Classes\.sfig\OpenWithProgids"; ValueType: string; ValueName: "ScieFig.Project"; ValueData: ""; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\ScieFig.Project"; ValueType: string; ValueName: ""; ValueData: "ScieFig Project"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\ScieFig.Project\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#ScieFigExecutableName},0"
Root: HKA; Subkey: "Software\Classes\ScieFig.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#ScieFigExecutableName}"" ""%1"""
Root: HKA; Subkey: "Software\Classes\Applications\{#ScieFigExecutableName}\SupportedTypes"; ValueType: string; ValueName: ".sfig"; ValueData: ""; Flags: uninsdeletevalue
#endif

; Only the full offline installer removes superseded stock CPU files.
; Unknown files, user-modified files and reparse points are preserved.
#ifdef ScieFigFullOffline
[InstallDelete]
Type: files; Name: "{app}\cellpose\_internal\_tcl_data\tzdata\Canada\East-Saskatchewan"; Check: IsKnownScieFigCpuFile('cellpose\_internal\_tcl_data\tzdata\Canada\East-Saskatchewan', '27cceb515f9b2ab2d441f7c1533064ad13c89a6a009c3f2f14842b217075e231')
Type: files; Name: "{app}\cellpose\_internal\_tcl_data\tzdata\US\Pacific-New"; Check: IsKnownScieFigCpuFile('cellpose\_internal\_tcl_data\tzdata\US\Pacific-New', 'b14c515d5823e7f6e4c67892fa376d54db748fab139c4d40db50f22d113bae4f')
Type: files; Name: "{app}\cellpose\_internal\libcrypto-3-x64.dll"; Check: IsKnownScieFigCpuFile('cellpose\_internal\libcrypto-3-x64.dll', '068eff510340d7c4f3ed7fc065e3189cfa55647dac2289c5cbe2b2b68244dd94')
Type: files; Name: "{app}\cellpose\_internal\libssl-3-x64.dll"; Check: IsKnownScieFigCpuFile('cellpose\_internal\libssl-3-x64.dll', 'c832b059ddd059ff3e6708f8713dc89638e935794f252fdcae88868b126d9617')
Type: files; Name: "{app}\cellpose\_internal\tcl8\8.4\platform-1.0.18.tm"; Check: IsKnownScieFigCpuFile('cellpose\_internal\tcl8\8.4\platform-1.0.18.tm', 'c96140d154c3bdc0a13a06c8b8b7628dfcd014df827704d1dbcb2b3b38349605')
Type: files; Name: "{app}\cellpose\_internal\tcl8\8.5\tcltest-2.5.3.tm"; Check: IsKnownScieFigCpuFile('cellpose\_internal\tcl8\8.5\tcltest-2.5.3.tm', 'f6931f88ae2a4e63d77eec83e58f5944d66c7ef5f335a51064e8023e0c842971')
Type: files; Name: "{app}\cellpose\_internal\tcl8\8.6\http-2.9.5.tm"; Check: IsKnownScieFigCpuFile('cellpose\_internal\tcl8\8.6\http-2.9.5.tm', '226347b0fae4a3ed9237ce64c998c2a88b4fdd3d7f85a081b7cab3e863feb13d')
Type: files; Name: "{app}\cellpose\_internal\torch-2.12.0+cpu.dist-info\INSTALLER"; Check: IsKnownScieFigCpuFile('cellpose\_internal\torch-2.12.0+cpu.dist-info\INSTALLER', 'ceebae7b8927a3227e5303cf5e0f1f7b34bb542ad7250ac03fbcde36ec2f1508')
Type: files; Name: "{app}\cellpose\_internal\torch-2.12.0+cpu.dist-info\LICENSE"; Check: IsKnownScieFigCpuFile('cellpose\_internal\torch-2.12.0+cpu.dist-info\LICENSE', 'f3543a3b25628d79af7d4d9f3a4114ec4bdfaa589f412c10987f89f3732745fd')
Type: files; Name: "{app}\cellpose\_internal\torch-2.12.0+cpu.dist-info\METADATA"; Check: IsKnownScieFigCpuFile('cellpose\_internal\torch-2.12.0+cpu.dist-info\METADATA', '74548d363fed0ddf0a6dc3d3d4d7e2f83c45ce2001ebeb5c027d7b14c5c321e9')
Type: files; Name: "{app}\cellpose\_internal\torch-2.12.0+cpu.dist-info\NOTICE"; Check: IsKnownScieFigCpuFile('cellpose\_internal\torch-2.12.0+cpu.dist-info\NOTICE', '1c3dec6c0342c7ed9e12af59b296c7bb1d394af5cf881db74191cc8299efce5c')
Type: files; Name: "{app}\cellpose\_internal\torch-2.12.0+cpu.dist-info\RECORD"; Check: IsKnownScieFigCpuFile('cellpose\_internal\torch-2.12.0+cpu.dist-info\RECORD', 'c8fdf2b1e2d539b8bee102b6d87094daf3232490f8997adec9cf87c0fec729e0')
Type: files; Name: "{app}\cellpose\_internal\torch-2.12.0+cpu.dist-info\REQUESTED"; Check: IsKnownScieFigCpuFile('cellpose\_internal\torch-2.12.0+cpu.dist-info\REQUESTED', 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855')
Type: files; Name: "{app}\cellpose\_internal\torch-2.12.0+cpu.dist-info\WHEEL"; Check: IsKnownScieFigCpuFile('cellpose\_internal\torch-2.12.0+cpu.dist-info\WHEEL', '28d468ca7a46bbe77a9a178923ecdfbdc1a5d6237ecbc05ec1b8820d7b05ddc6')
Type: files; Name: "{app}\cellpose\_internal\torch-2.12.0+cpu.dist-info\entry_points.txt"; Check: IsKnownScieFigCpuFile('cellpose\_internal\torch-2.12.0+cpu.dist-info\entry_points.txt', '72ba54dc1186d950460c57b009875635e78314ee5d4872d276137c1ff61b762e')
Type: files; Name: "{app}\cellpose\_internal\torch-2.12.0+cpu.dist-info\top_level.txt"; Check: IsKnownScieFigCpuFile('cellpose\_internal\torch-2.12.0+cpu.dist-info\top_level.txt', '32c05c7c9c8c535e655b579fbb9c3b4f377831e9eb6078ae6a2c5b1cc7c0a1ca')
Type: dirifempty; Name: "{app}\cellpose\_internal\torch-2.12.0+cpu.dist-info"; Check: IsRegularScieFigPath('cellpose\_internal\torch-2.12.0+cpu.dist-info')

[Code]
function ScieFigGetFileAttributes(Path: String): LongWord;
  external 'GetFileAttributesW@kernel32.dll stdcall';

function IsRegularScieFigPath(Rel: String): Boolean;
var Base, P, Parent: String; Attr: LongWord;
begin
  Result := False;
  Base := RemoveBackslashUnlessRoot(ExpandConstant('{app}'));
  P := AddBackslash(Base) + Rel;
  repeat
    Attr := ScieFigGetFileAttributes(P);
    if (Attr = $FFFFFFFF) or ((Attr and $400) <> 0) then Exit;
    if CompareText(P, Base) = 0 then Break;
    Parent := ExtractFileDir(P);
    if Length(Parent) < Length(Base) then Exit;
    P := Parent;
  until False;
  Result := True;
end;

function IsKnownScieFigCpuFile(Rel, ExpectedSHA256: String): Boolean;
var P: String;
begin
  Result := False;
  if not IsRegularScieFigPath(Rel) then Exit;
  P := ExpandConstant('{app}\') + Rel;
  if not FileExists(P) then Exit;
  try
    Result := CompareText(GetSHA256OfFile(P), ExpectedSHA256) = 0;
  except
    Result := False;
  end;
end;
#endif
