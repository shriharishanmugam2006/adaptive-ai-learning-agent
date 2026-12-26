@echo off
setlocal
title Start FreeLLMAPI for Lumina Learn

set "FREELLMAPI_EXE=%LOCALAPPDATA%\Programs\freellmapi-desktop\FreeLLMAPI.exe"
set "PORT=31415"

echo ========================================================
echo   Lumina Learn - FreeLLMAPI Automatic Launcher
echo ========================================================
echo.

REM Check if FreeLLMAPI is already listening on port 31415
powershell -NoProfile -Command "try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1', %PORT%); $c.Close(); exit 0 } catch { exit 1 }" >nul 2>&1
if "%ERRORLEVEL%"=="0" (
    echo [OK] FreeLLMAPI is already running on http://127.0.0.1:%PORT%/v1
    echo      No extra copy was started.
    echo.
    ping -n 3 127.0.0.1 >nul
    exit /b 0
)

if not exist "%FREELLMAPI_EXE%" (
    echo [ERROR] Could not find FreeLLMAPI Desktop at:
    echo         %FREELLMAPI_EXE%
    echo.
    echo Please make sure FreeLLMAPI Desktop is installed.
    echo.
    pause
    exit /b 1
)

echo Starting FreeLLMAPI Desktop...
start "" "%FREELLMAPI_EXE%"

echo Waiting for FreeLLMAPI to become ready on port %PORT%...
set /a TRIES=0

:WAIT_LOOP
set /a TRIES+=1
powershell -NoProfile -Command "try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1', %PORT%); $c.Close(); exit 0 } catch { exit 1 }" >nul 2>&1
if "%ERRORLEVEL%"=="0" (
    echo.
    echo [SUCCESS] FreeLLMAPI is ready! You can now use Lumina Learn.
    echo.
    ping -n 3 127.0.0.1 >nul
    exit /b 0
)
if %TRIES% GEQ 30 (
    echo.
    echo [FAILED] FreeLLMAPI did not open port %PORT% within 30 seconds.
    echo          Please check the FreeLLMAPI Desktop window to confirm its server is enabled.
    echo.
    pause
    exit /b 1
)
ping -n 2 127.0.0.1 >nul
goto WAIT_LOOP
