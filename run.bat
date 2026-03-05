@echo off
cd /d "%~dp0"
python rtsp_switcher.py --config streams.json
pause
