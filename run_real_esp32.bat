@echo off
title Smart Energy Meter - Real ESP32 Hardware Server
color 0B
cls

echo ==================================================================
echo   SMART ENERGY METER - REAL ESP32 HARDWARE SERVER (NO SIMULATOR)
echo ==================================================================
echo.

python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python was not found in your system PATH!
    echo Download Python from https://www.python.org/downloads/
    echo IMPORTANT: Check "Add python.exe to PATH" during installation.
    echo.
    pause
    exit /b 1
)

echo [INFO] Detecting this Windows Laptop IPv4 Address...
echo        (Use this IP inside SmartMeter_Firmware.ino -> BACKEND_TELEMETRY_URL)
echo ------------------------------------------------------------------
ipconfig | findstr /i "IPv4"
echo ------------------------------------------------------------------
echo.

echo [1/2] Starting Backend REST Server (Waiting for Real ESP32)...
start "Energy Meter Server (Real ESP32)" cmd /k "python server.py"

timeout /t 2 /nobreak >nul

echo [2/2] Opening Live Dashboard in Browser...
start http://127.0.0.1:8080

echo.
echo ==================================================================
echo   SERVER IS LIVE AND WAITING FOR REAL ESP32 TELEMETRY!
echo   Dashboard URL: http://127.0.0.1:8080
echo.
echo   Note: Make sure Windows Firewall allows Python on Private/Home network.
echo   To stop: Close the server Command Prompt window or press Ctrl+C.
echo ==================================================================
echo.
pause
