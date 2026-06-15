@echo off
echo ============================================
echo  VoxShift Video - Installer (Windows)
echo ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo Python was not found. Please install Python 3.10+ from
    echo https://www.python.org/downloads/ and run this again.
    pause
    exit /b 1
)

echo Installing required packages...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

echo.
echo ============================================
echo  Install complete!
echo  Run "run.bat" or "python main.py" to start.
echo ============================================
pause
