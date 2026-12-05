@echo off
chcp 65001 >nul
setlocal
title EchoLoop Modern
cd /d "%~dp0"

set "UV_CMD="
for %%I in (uv.exe) do set "UV_CMD=%%~$PATH:I"
if not defined UV_CMD if exist "%USERPROFILE%\.local\bin\uv.exe" set "UV_CMD=%USERPROFILE%\.local\bin\uv.exe"
if not defined UV_CMD if exist "%USERPROFILE%\.cargo\bin\uv.exe" set "UV_CMD=%USERPROFILE%\.cargo\bin\uv.exe"
if not defined UV_CMD (
  echo [EchoLoop] 未检测到 uv，请先安装：https://docs.astral.sh/uv/
  pause
  exit /b 1
)

"%UV_CMD%" run python scripts\start_modern.py %*
if errorlevel 1 (
  if not defined ECHOLOOP_NO_PAUSE pause
  exit /b 1
)
