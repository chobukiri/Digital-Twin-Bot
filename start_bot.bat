@echo off
rem Double-click to start the Digital Twin bot in the background (no window stays open).
rem Stop or restart it from Discord: type "bot panel" in #twin-console.
cd /d "%~dp0"
python main_bot.py
if errorlevel 1 (
    rem It did not start: keep the window open so the reason can be read.
    pause
) else (
    timeout /t 5 >nul
)
