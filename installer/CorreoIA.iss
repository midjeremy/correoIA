; Instalador de CorreoIA (Inno Setup 6). Lo compila GitHub Actions:
;   iscc /DMyAppVersion=1.3.0 /DMySourceExe=..\dist\CorreoIA.exe installer\CorreoIA.iss
;
; - Se instala para el usuario actual, sin permisos de administrador, en
;   %LOCALAPPDATA%\Programs\CorreoIA (la misma carpeta que el script de PowerShell).
; - Aparece en "Agregar o quitar programas".
; - Al desinstalar pregunta si borrar también los datos (cuentas, correos y secretos).

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif
#ifndef MySourceExe
  #define MySourceExe "..\dist\CorreoIA.exe"
#endif

#define MyAppName "CorreoIA"
#define MyAppExe "CorreoIA.exe"
#define MyAppURL "https://github.com/midjeremy/correoIA"

[Setup]
; No cambiar nunca este AppId: identifica la app para actualizar y desinstalar
AppId={{2BD747B2-D7FD-41DC-94BF-063B38F00E24}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=CorreoIA
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={localappdata}\Programs\{#MyAppName}
DisableDirPage=yes
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=CorreoIA-Setup-{#MyAppVersion}
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\{#MyAppExe}
UninstallDisplayName={#MyAppName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"
Name: "autostart"; Description: "Iniciar CorreoIA con Windows (en la bandeja del sistema)"; GroupDescription: "Opciones:"; Flags: unchecked

[Files]
Source: "{#MySourceExe}"; DestDir: "{app}"; DestName: "{#MyAppExe}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Registry]
; Mismo valor que crea la propia app en Configuración → Iniciar con Windows
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#MyAppName}"; ValueData: """{app}\{#MyAppExe}"" --minimized"; Tasks: autostart; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Abrir CorreoIA ahora"; Flags: nowait postinstall skipifsilent

[Code]
procedure CloseRunningApp();
var
  ResultCode: Integer;
begin
  { Cerrar CorreoIA si está abierta (también si está oculta en la bandeja) }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#MyAppExe}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Sleep(800);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CloseRunningApp();
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  CloseRunningApp();
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  ResultCode: Integer;
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    { El inicio con Windows lo puede haber creado la app: quitarlo siempre }
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', '{#MyAppName}');
    DeleteFile(ExpandConstant('{app}\CorreoIA.old.exe'));
    DataDir := ExpandConstant('{userappdata}\{#MyAppName}');
    { En modo silencioso (desinstalación desde la propia app) los datos ya se borraron o se conservan }
    if (not UninstallSilent()) and DirExists(DataDir) then
    begin
      if MsgBox('¿Borrar también tus datos de CorreoIA?' + #13#10#13#10 +
                'Se eliminarán tus cuentas, correos guardados, resúmenes, configuración y secretos cifrados (' + DataDir + ').' + #13#10 +
                'Si eliges No, se conservarán por si vuelves a instalar CorreoIA.',
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      begin
        DelTree(DataDir, True, True, True);
        { Clave de cifrado guardada en el Administrador de credenciales (python-keyring usa el nombre
          del servicio como destino y, a veces, "usuario@servicio") }
        Exec(ExpandConstant('{sys}\cmdkey.exe'), '/delete:{#MyAppName}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
        Exec(ExpandConstant('{sys}\cmdkey.exe'), '/delete:LegacyGeneric:target={#MyAppName}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
        Exec(ExpandConstant('{sys}\cmdkey.exe'), '/delete:master_key@{#MyAppName}', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
      end;
    end;
  end;
end;
