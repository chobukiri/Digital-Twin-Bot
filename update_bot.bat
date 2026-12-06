@echo off
rem For the bot laptop (PLAN.md "Later"): double-click to get the newest code from GitHub, then start the bot.
rem The laptop only pulls: it never edits or pushes, so the update can never clash with the main PC.
cd /d "%~dp0"
git diff --quiet HEAD -- 2>nul
if errorlevel 1 (
    echo Files were changed on this computer, so nothing was updated.
    echo This laptop only runs the bot: make changes on the main PC and push them.
    pause
    exit /b 1
)
echo Getting the newest code from GitHub...
git pull --ff-only
if errorlevel 1 (
    echo The update did not work: see the lines above. The bot was not touched.
    pause
    exit /b 1
)
echo Installing anything new the bot needs...
python -m pip install -q -r requirements.txt
if errorlevel 1 (
    echo Installing failed: see the lines above. The bot was not touched.
    pause
    exit /b 1
)
python main_bot.py
if errorlevel 1 (
    echo.
    echo If it says the bot is already running: type "bot panel" in #twin-console and press Restart,
    echo so it uses the new code.
    pause
) else (
    timeout /t 5 >nul
)
