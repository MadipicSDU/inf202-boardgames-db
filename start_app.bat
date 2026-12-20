@echo off
title INF 202 — BoardGames DB Studio
cd /d "%~dp0"
echo Starting INF 202 BoardGames DB Studio on http://127.0.0.1:8000 ...
start "" http://127.0.0.1:8000
python server.py --port 8000
pause
