@echo off
title HPC OTP Session
cd /d "%~dp0.."
set "CONFIG=%~1"
if "%CONFIG%"=="" (
  echo ERROR: config path required. Pass configs\hpc_ai_config.^<cluster^>.json
  exit /b 1
)
echo.
echo HPC OTP Session
echo Config: %CONFIG%
echo Password: automatic from local saved credentials
echo OTP: look for SSH prompt "Verification code:" in this window
echo   step 1/2 - data host
echo   step 2/2 - login host
echo Window closes automatically after both hosts are connected.
echo.
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0hpc_otp_session_window.ps1" -Config "%CONFIG%"
set EXITCODE=%ERRORLEVEL%
if not "%EXITCODE%"=="0" (
  echo.
  echo Connection incomplete. Check network/VPN path or retry with a fresh OTP.
  echo.
  pause
)
exit /b %EXITCODE%
