[Setup]
AppName=Tro Ly Man Hinh
AppVersion=1.0
DefaultDirName={autopf}\TroLyManHinh
DefaultGroupName=Tro Ly Man Hinh
PrivilegesRequired=lowest
OutputDir=output
SetupIconFile=icon.ico
OutputBaseFilename=CaiDat_TroLyManHinh

[Files]
Source: "dist\TroLyManHinh.exe"; DestDir: "{app}"

[Icons]
Name: "{group}\Tro Ly Man Hinh"; Filename: "{app}\TroLyManHinh.exe"
Name: "{autodesktop}\Tro Ly Man Hinh"; Filename: "{app}\TroLyManHinh.exe"

[Run]
Filename: "{app}\TroLyManHinh.exe"; Flags: nowait postinstall skipifsilent
