@echo off
setlocal

where gradle >nul 2>&1
if errorlevel 1 (
    echo Add Gradle 8.2.1 and JDK 17 to PATH before building.
    exit /b 1
)

call gradle -p "%~dp0." :app:assembleDebug
if errorlevel 1 exit /b 1

echo Test APK: "%~dp0app\build\outputs\apk\debug\app-debug.apk"
