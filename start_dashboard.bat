@echo off
rem Opens the owner dashboard on this computer only (read-only). Close this window to stop it.
cd /d "%~dp0"
python -m streamlit run owner_dashboard.py --server.address 127.0.0.1 --server.port 8765 --browser.gatherUsageStats false --client.toolbarMode viewer
pause
