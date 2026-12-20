; Instalador do ExileIntegration (Inno Setup 6.4 ou mais novo). Compilado por scripts/build_installer.py, que prepara
; a pasta Stage e define Version, NumericVersion, Stage e Output.
; Só para o usuário atual: sem administrador, sem PATH, sem serviço e sem nada que inicie com o Windows.

#ifndef Version
  #error Use scripts/build_installer.py
#endif

[Setup]
AppId={{7C0B7C1E-4E7B-4B62-9A5D-3F1C52D0A920}
AppName=ExileIntegration
AppVersion={#Version}
AppPublisher=ExileIntegration contributors
; O Windows só aceita números aqui; o nome completo da versão vai no texto.
VersionInfoVersion={#NumericVersion}
VersionInfoTextVersion={#Version}
VersionInfoProductTextVersion={#Version}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
; Fora de AppData: lá, um cliente de IA empacotado pode ver uma cópia separada dos dados.
DefaultDirName={%USERPROFILE}\ExileIntegration
DisableDirPage=yes
DisableProgramGroupPage=yes
CloseApplications=no
UninstallDisplayName=ExileIntegration
LicenseFile={#Stage}\LICENSE
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
OutputDir={#Output}
OutputBaseFilename=ExileIntegration-{#Version}-instalador

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "claudedesktop"; Description: "Conectar ao Claude Desktop"; GroupDescription: "O que o Claude consultar sobre o seu personagem vai para a Anthropic. Dá para desfazer em Configurações."; Check: HasClaudeDesktop

[InstallDelete]
; Atualização: tira o código antigo. A build, o histórico e o POE2-MCP ficam.
Type: filesandordirs; Name: "{app}\src"
Type: filesandordirs; Name: "{app}\python"

[Dirs]
Name: "{app}\config"
Name: "{app}\data"

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\ExileIntegration"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m exileintegration.desktop"; WorkingDir: "{app}"; Comment: "Contexto do Path of Exile 2 para assistentes de IA"

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m exileintegration.desktop"; WorkingDir: "{app}"; Description: "Abrir o ExileIntegration"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\src"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\poe2-mcp"
Type: files; Name: "{app}\ExileIntegration.mcpb"
Type: dirifempty; Name: "{app}"

[Code]
function HasClaudeDesktop: Boolean;
begin
  Result := (GetEnv('EXILE_CLAUDE_DESKTOP_DIR') <> '')
    or DirExists(ExpandConstant('{localappdata}\Claude-Data'))
    or DirExists(ExpandConstant('{localappdata}\Packages\Claude_pzs8sxrjxfjjc'))
    or DirExists(ExpandConstant('{userappdata}\Claude'));
end;

{ Executa um módulo com o Python instalado, sem janela. Devolve o código de saída e a última linha escrita. }
function RunModule(Parameters: String; var LastLine: String): Integer;
var
  Output: TExecOutput;
  Index: Integer;
begin
  LastLine := '';
  Result := -1;
  try
    if not ExecAndCaptureOutput(ExpandConstant('{app}\python\python.exe'), '-X utf8 -m ' + Parameters,
        ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Result, Output) then
      Result := -1;
    for Index := 0 to GetArrayLength(Output.StdOut) - 1 do
      if Trim(Output.StdOut[Index]) <> '' then
        LastLine := Trim(Output.StdOut[Index]);
  except
    Log('Falha ao executar ' + Parameters + ': ' + GetExceptionMessage);
  end;
  Log(Parameters + ' -> ' + IntToStr(Result) + ': ' + LastLine);
end;

function Locked(FileName: String): Boolean;
var
  Stream: TFileStream;
begin
  Result := False;
  if FileExists(FileName) then
    try
      Stream := TFileStream.Create(FileName, fmOpenReadWrite);
      Stream.Free;
    except
      Result := True;
    end;
end;

{ O Windows não deixa abrir para gravação um programa em execução. }
function InUse: Boolean;
begin
  Result := Locked(ExpandConstant('{app}\python\python.exe')) or Locked(ExpandConstant('{app}\python\pythonw.exe'));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Folder: String;
begin
  Result := '';
  Folder := ExpandConstant('{app}');
  { Nunca por cima de uma pasta que não seja de uma instalação anterior: src e python são apagadas ao atualizar. }
  if FileExists(Folder + '\pyproject.toml') or DirExists(Folder + '\.git')
      or ((DirExists(Folder + '\src') or DirExists(Folder + '\python')) and not FileExists(Folder + '\unins000.exe')) then
    Result := 'A pasta ' + Folder + ' já existe e não é de uma instalação anterior. Renomeie-a e tente de novo.'
  else if InUse then
    Result := 'O ExileIntegration está em uso. Feche a janela dele e os clientes de IA (o Claude Desktop, pelo ícone perto do relógio, Sair) e tente de novo.';
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo,
  MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := MemoDirInfo + NewLine + NewLine;
  if MemoTasksInfo <> '' then
    Result := Result + MemoTasksInfo + NewLine + NewLine;
  Result := Result + 'Download do GitHub durante a instalação:' + NewLine
    + Space + 'POE2-MCP, o catálogo de habilidades e itens (cerca de 100 MB instalado).' + NewLine
    + Space + 'É um programa separado, de outro autor, sob a licença AGPL-3.0:' + NewLine
    + Space + 'https://github.com/HivemindOverlord/poe2-mcp';
end;

procedure DownloadCatalog;
var
  LastLine: String;
begin
  while True do begin
    WizardForm.StatusLabel.Caption := 'Baixando e conferindo o POE2-MCP. Pode levar alguns minutos...';
    if RunModule('exileintegration.integrations.poe2_mcp.download', LastLine) = 0 then
      Exit;
    if SuppressibleMsgBox('O catálogo não foi baixado.' + #13#10#13#10 + LastLine + #13#10#13#10
        + 'Sem ele, as consultas de habilidades e itens não funcionam. Se cancelar, a instalação continua, e dá para baixar depois em Configurações, Bases de dados.',
        mbError, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY then
      Exit;
  end;
end;

procedure ConnectClaudeDesktop;
var
  LastLine: String;
  Code: Integer;
begin
  while True do begin
    WizardForm.StatusLabel.Caption := 'Conectando ao Claude Desktop...';
    Code := RunModule('exileintegration.clients configurar claude-desktop --aplicar', LastLine);
    if Code = 0 then
      Exit;
    if Code = 3 then
      LastLine := 'O Claude Desktop está aberto. Feche-o por completo (ícone perto do relógio, Sair) e clique em Repetir.';
    if SuppressibleMsgBox('O Claude Desktop ainda não foi conectado.' + #13#10#13#10 + LastLine + #13#10#13#10
        + 'Se cancelar, a instalação continua, e dá para conectar depois em Configurações, Clientes de IA.',
        mbError, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY then
      Exit;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  LastLine: String;
begin
  if CurStep <> ssPostInstall then
    Exit;
  DownloadCatalog;
  RunModule('exileintegration.clients extensao', LastLine);
  if WizardIsTaskSelected('claudedesktop') then
    ConnectClaudeDesktop;
end;

function InitializeUninstall: Boolean;
begin
  Result := True;
  while InUse do
    if SuppressibleMsgBox('O ExileIntegration está em uso. Feche a janela dele e os clientes de IA (o Claude Desktop, pelo ícone perto do relógio, Sair) e clique em Repetir.',
        mbError, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY then begin
      Result := False;
      Exit;
    end;
end;

procedure RemoveRegistrations;
var
  LastLine: String;
begin
  while RunModule('exileintegration.clients desinstalar', LastLine) <> 0 do
    if SuppressibleMsgBox('Um cadastro nos clientes de IA não foi removido.' + #13#10#13#10 + LastLine + #13#10#13#10
        + 'Se cancelar, a desinstalação continua, e o cadastro fica apontando para um programa que não existe mais.',
        mbError, MB_RETRYCANCEL, IDCANCEL) <> IDRETRY then
      Exit;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Folder: String;
begin
  Folder := ExpandConstant('{app}');
  if CurUninstallStep = usUninstall then
    RemoveRegistrations;
  if (CurUninstallStep = usPostUninstall) and (DirExists(Folder + '\config') or DirExists(Folder + '\data')) then
    if (ExpandConstant('{param:apagardados|0}') = '1')
        or (SuppressibleMsgBox('Apagar também a sua build, os itens importados e o histórico do personagem?' + #13#10#13#10
          + 'Se escolher Não, eles ficam em ' + Folder + '.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES) then begin
      DelTree(Folder + '\config', True, True, True);
      DelTree(Folder + '\data', True, True, True);
      RemoveDir(Folder);
    end;
end;
