; K-Antet kurulum programı (Inno Setup 6). Bütün kullanıcılara, Program Files'a kurar; yönetici izni ister.
; Derleme: tools\kurulum_hazirla.py (sürümü antet\__init__.py'den okur, ek dosyaları hazırlar, ISCC'yi çalıştırır).
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define AppName "K-Antet"
#define SrcDir "..\dist\K-Antet"
#define ExtraDir "..\dist\kurulum_ek"

[Setup]
AppId={{6F1C2A4E-8B3D-4F7A-9E21-5C0D7B3A9F14}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppName}
AppComments=Teknik resim antet denetimi, düzeltme ve raporlama
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist
OutputBaseFilename=K-Antet_Setup
SetupIconFile=..\antet\assets\K-Antet.ico
UninstallDisplayIcon={app}\K-Antet.exe
UninstallDisplayName={#AppName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=no
CloseApplications=yes
RestartApplications=no
VersionInfoVersion={#AppVersion}
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} kurulum programı

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SrcDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#ExtraDir}\*"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\K-Antet.exe"; WorkingDir: "{app}"
Name: "{autoprograms}\{#AppName} Kullanım Kılavuzu"; Filename: "{app}\Kullanim_Kilavuzu.pdf"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\K-Antet.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\K-Antet.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
{ Daha önce Kur.cmd ile bu kullanıcıya kurulmuş kopya kaldırılır (kullanıcı kararı); ayarlar (%APPDATA%\AntetKontrol) korunur. }
procedure CurStepChanged(CurStep: TSetupStep);
var
  OldDir: string;
begin
  if CurStep = ssPostInstall then
  begin
    OldDir := ExpandConstant('{localappdata}\Programs\K-Antet');
    if DirExists(OldDir) then
      DelTree(OldDir, True, True, True);
    DeleteFile(ExpandConstant('{userdesktop}\K-Antet.lnk'));
    DeleteFile(ExpandConstant('{userprograms}\K-Antet.lnk'));
  end;
end;
