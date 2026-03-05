@echo off
echo === RTSP Virtual Cam Switcher - Setup ===
echo.

:: Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found. Install from https://python.org
    pause
    exit /b 1
)
echo [OK] Python found

:: Install dependencies
echo.
echo Installing Python dependencies...
pip install pyvirtualcam opencv-python numpy

echo.
echo === Setup complete ===
echo.
echo IMPORTANT: You need a virtual camera driver installed:
echo   Option A (recommended): Install OBS Studio and enable Virtual Camera
echo     - Download: https://obsproject.com
echo     - After installing, launch OBS once and click "Start Virtual Camera"
echo       (this registers the driver; you can close OBS after)
echo.
echo   Option B: Unity Capture (lightweight, no OBS needed)
echo     - Download: https://github.com/schellingb/UnityCapture/releases
echo     - Run Install.bat from the zip
echo.
pause
