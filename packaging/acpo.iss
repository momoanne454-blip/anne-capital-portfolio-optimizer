; Installateur Windows d'ACPO (Inno Setup 6).
; Compilé par packaging/build_windows.ps1 : iscc /DAppVersion=x.y.z packaging\acpo.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{EC9228E0-CA61-416D-9E7C-67C442F100EA}
AppName=ANNE CAPITAL PORTFOLIO OPTIMIZER
AppVersion={#AppVersion}
AppVerName=ACPO {#AppVersion}
AppPublisher=ANNE CAPITAL ADVISORY
DefaultDirName={autopf}\ANNE CAPITAL ADVISORY\ACPO
DefaultGroupName=ANNE CAPITAL ADVISORY
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=ACPO-Setup-{#AppVersion}
SetupIconFile=..\src\acpo\resources\branding\acpo.ico
UninstallDisplayIcon={app}\ACPO.exe
UninstallDisplayName=ANNE CAPITAL PORTFOLIO OPTIMIZER {#AppVersion}
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
WizardStyle=modern
VersionInfoVersion={#AppVersion}
VersionInfoCompany=ANNE CAPITAL ADVISORY
VersionInfoProductName=ANNE CAPITAL PORTFOLIO OPTIMIZER

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\ACPO\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dist\GUIDE_UTILISATEUR.pdf"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\ACPO"; Filename: "{app}\ACPO.exe"; Comment: "ANNE CAPITAL PORTFOLIO OPTIMIZER"
Name: "{group}\Guide d'utilisation ACPO"; Filename: "{app}\GUIDE_UTILISATEUR.pdf"
Name: "{group}\{cm:UninstallProgram,ACPO}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\ACPO"; Filename: "{app}\ACPO.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ACPO.exe"; Description: "{cm:LaunchProgram,ACPO}"; Flags: nowait postinstall skipifsilent

[Messages]
fr.FinishedLabel=ACPO est installé. Vos données seront enregistrées dans %APPDATA%\AnneCapital\ACPO ; la désinstallation ne les supprime pas.
