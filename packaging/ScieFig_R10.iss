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

; DistDir must already contain resources\license_public_key.pem and no private key material.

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
Name: "{autoprograms}\{#ScieFigName} Getting Started"; Filename: "{app}\_internal\resources\ScieFig_R10_Activation_Guide.txt"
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
