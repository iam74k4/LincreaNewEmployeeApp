; Inno Setup の設定（Windows で実行する）: iscc packaging\installer.iss
; 先に pyinstaller packaging\examapp.spec で dist\過去問テスト採点\ を作っておく。
; 管理者権限なしで、ユーザーごとに入れる（データは %LOCALAPPDATA%\過去問テスト採点 に置かれ、アンインストールしても残る）。

#define AppName "過去問テスト採点"
#define AppVersion "0.1.0"

[Setup]
AppId={{6B1F7E52-3C8A-4E1F-9F0D-5B2C8E7A4D11}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=setup-past-exam-trainer-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"

[Tasks]
Name: "desktopicon"; Description: "デスクトップにアイコンを作る"; Flags: unchecked

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "{#AppName} を起動する"; Flags: nowait postinstall skipifsilent
