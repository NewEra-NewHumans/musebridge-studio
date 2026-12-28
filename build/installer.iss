; MuseBridge Studio 安装程序（Inno Setup 6）
; 用户数据在 %LOCALAPPDATA%\MuseBridgeStudio，安装/升级/卸载默认不触碰；
; 卸载时询问是否同时删除用户数据。安装程序不包含任何 API Key。
#define AppName "MuseBridge Studio"
#define AppVersion "0.7.3"
#define AppExe "MuseBridge Studio.exe"

[Setup]
AppId={{8F3A2B1C-6D4E-4A9F-B2C7-1E5D9A0F3B62}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={autopf}\MuseBridge Studio
DefaultGroupName={#AppName}
OutputDir=..\dist\installer
OutputBaseFilename=MuseBridgeStudio-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
UninstallDisplayName={#AppName}
CloseApplications=yes

[Languages]
; 官方 Inno Setup 不自带 ChineseSimplified.isl（属非官方翻译），CI 上引用会
; 编译失败；安装向导暂用英文，软件界面本身仍是简体中文默认。
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; Flags: unchecked

[Files]
Source: "..\dist\MuseBridge Studio\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "启动 {#AppName}"; Flags: nowait postinstall skipifsilent

[Code]
function InitializeSetup(): Boolean;
var
  WebView2Key: String;
begin
  Result := True;
  { WebView2 运行时检测：Windows 11 自带，Windows 10 多数已随 Edge 安装 }
  WebView2Key := 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  if not RegKeyExists(HKLM, WebView2Key) and
     not RegKeyExists(HKCU, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}') then
  begin
    if MsgBox('未检测到 Microsoft WebView2 运行时，MuseBridge Studio 界面需要它。' + #13#10 +
              '请先安装 WebView2 Runtime（微软官网免费下载）后再运行本软件。' + #13#10 +
              '仍要继续安装吗？', mbConfirmation, MB_YESNO) = IDNO then
      Result := False;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\MuseBridgeStudio');
    if DirExists(DataDir) then
    begin
      if MsgBox('是否同时删除用户数据（数据库、媒体、账号与备份）？' + #13#10 +
                '选择“否”保留数据，重装后可继续使用。' + #13#10 + DataDir,
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
    end;
  end;
end;
