@echo off
setlocal EnableExtensions

set "MODE=%~1"
if "%MODE%"=="" set "MODE=dryrun"
set "PS_MODE="
if /I "%MODE%"=="dryrun" set "PS_MODE=DryRun"
if /I "%MODE%"=="register" set "PS_MODE=Register"
if /I "%MODE%"=="weekly-register" set "PS_MODE=WeeklyRegister"
if /I "%MODE%"=="register-all" set "PS_MODE=RegisterAll"
if not defined PS_MODE goto usage

for %%I in ("%~dp0..\..") do set "REPO_ROOT=%%~fI"
set "REGISTRAR=%~dp0register_baldr_scheduled_tasks.ps1"
if not exist "%REGISTRAR%" (
  echo Registrar missing: %REGISTRAR%
  exit /b 2
)

echo Mode: %PS_MODE%
echo This command previews or applies the repository registration contract.
echo Fixed Taipei triggers use +08:00; create operations require an explicit principal SID.
powershell.exe -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%REGISTRAR%" -Mode "%PS_MODE%" -RepoRoot "%REPO_ROOT%" -CreatePrincipalSid "%~2"
exit /b %ERRORLEVEL%

:usage
echo Usage: scripts\scheduled\register_baldr_scheduled_tasks.cmd dryrun^|register^|register-all^|weekly-register [create-principal-sid]
exit /b 2
