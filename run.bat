@echo off
python main.py
if errorlevel 1 (
    echo.
    echo The app closed with an error. See the message above,
    echo or check: %USERPROFILE%\.voxshift_video\error.log
)
pause
