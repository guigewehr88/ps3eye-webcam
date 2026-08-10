@echo off
rem Mesma coisa, mas com console visivel: use quando algo der errado e voce
rem precisar ver a mensagem de erro.
cd /d "%~dp0"
".venv\Scripts\python.exe" -m ps3eye_webcam
echo.
echo ---- o programa encerrou ----
pause
