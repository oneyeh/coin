@echo off
echo ===================================================
echo Preparing Portable Python 3.13 Environment...
echo ===================================================

set "PYTHON_URL=https://www.python.org/ftp/python/3.13.2/python-3.13.2-embed-amd64.zip"
set "PYTHON_DIR=python_env"
set "PIP_URL=https://bootstrap.pypa.io/get-pip.py"

if exist "%PYTHON_DIR%" (
    echo [1/5] Deleting old python_env folder...
    rmdir /s /q "%PYTHON_DIR%"
)
mkdir "%PYTHON_DIR%"

echo [2/5] Downloading Embedded Python 3.13 to %PYTHON_DIR%...
curl.exe -fSLo python_embed.zip %PYTHON_URL%
tar.exe -xf python_embed.zip -C "%PYTHON_DIR%"
del python_embed.zip

echo [3/5] Enabling site-packages for pip...
echo import site>> "%PYTHON_DIR%\python313._pth"
echo ..>> "%PYTHON_DIR%\python313._pth"

echo [4/5] Downloading and installing pip...
curl.exe -fSLo get-pip.py %PIP_URL%
"%PYTHON_DIR%\python.exe" get-pip.py
del get-pip.py

echo [5/5] Installing requirements...
"%PYTHON_DIR%\python.exe" -m pip install -r requirements.txt

echo ===================================================
echo Done! You can now use run.bat to start the app.
echo ===================================================
pause
