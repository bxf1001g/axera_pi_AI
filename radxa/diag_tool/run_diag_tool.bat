@echo off
REM Axonyx Cubie Field Bench — live stream + gun control
cd /d "%~dp0..\.."
py -3 -m pip install -q -r radxa\diag_tool\requirements.txt 2>nul
py -3 radxa\diag_tool\app.py
