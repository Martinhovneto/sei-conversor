; Instalador do Windows (Inno Setup 6.3+). Compilar depois do PyInstaller:
;   iscc /DAppVersion=1.0.0 packaging\windows\instalador.iss
#define AppName "SEI Conversor"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6F1D2C8A-3B4E-4C1F-9A7E-5D2B8E4F0A13}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=SEI Conversor
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Instala sem pedir administrador (pasta do usuário); quem for admin pode escolher "todos os usuários".
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\dist
OutputBaseFilename=SEI-Conversor-{#AppVersion}-Windows-x64-Instalador
SetupIconFile=..\..\sei_conversor\recursos\icone.ico
UninstallDisplayIcon={app}\SEI Conversor.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "sendto"; Description: "Adicionar ao menu ""Enviar para"" do Explorador de Arquivos"; GroupDescription: "Integração:"

[Files]
Source: "..\..\dist\SEI Conversor\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\SEI Conversor.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\SEI Conversor.exe"; Tasks: desktopicon
Name: "{usersendto}\{#AppName}"; Filename: "{app}\SEI Conversor.exe"; Tasks: sendto

[Run]
Filename: "{app}\SEI Conversor.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
