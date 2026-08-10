@echo off
rem Atalho de um clique. Usa pythonw para nao abrir janela de console.
cd /d "%~dp0"
start "PS3 Eye" ".venv\Scripts\pythonw.exe" -m ps3eye_webcam
