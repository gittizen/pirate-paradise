[Setup]
AppId={{A7B3E1C4-6D28-4F0A-9C55-1E8A4B7D02F6}
AppName=Pirate Paradise
AppVersion=0.0.8
AppPublisher=Pirate Paradise
DefaultDirName={autopf}\Pirate Paradise
DefaultGroupName=Pirate Paradise
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=PirateParadise-0.0.8-setup
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\Pirate Paradise.exe
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
PrivilegesRequired=lowest

[Files]
Source: "..\dist\Pirate Paradise\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Pirate Paradise"; Filename: "{app}\Pirate Paradise.exe"
Name: "{group}\Pirate Paradise — Game"; Filename: "{app}\Pirate Paradise.exe"; Parameters: "--mode deals"
Name: "{autodesktop}\Pirate Paradise"; Filename: "{app}\Pirate Paradise.exe"
Name: "{autodesktop}\Pirate Paradise — Game"; Filename: "{app}\Pirate Paradise.exe"; Parameters: "--mode deals"

[Run]
Filename: "{app}\Pirate Paradise.exe"; Description: "Spustit Pirate Paradise"; Flags: nowait postinstall skipifsilent
