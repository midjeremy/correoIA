@echo off
REM Compila CorreoIA.exe en la carpeta dist\
REM Requisitos: Python 3.10+ instalado (marcar "Add Python to PATH" y "tcl/tk").

cd /d "%~dp0"
if not exist .venv (
    python -m venv .venv || goto :error
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller || goto :error

pyinstaller --noconfirm --onefile --windowed --name CorreoIA ^
    --collect-all customtkinter ^
    --hidden-import keyring.backends.Windows --hidden-import pystray._win32 --icon icon.ico ^
    --exclude-module yaml ^
    main.py || goto :error

echo.
echo Listo: dist\CorreoIA.exe
pause
exit /b 0

:error
echo.
echo Hubo un error durante la compilacion.
pause
exit /b 1
