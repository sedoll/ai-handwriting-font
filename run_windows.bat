@echo off
chcp 65001 > nul
setlocal
cd /d "%~dp0"
where py >nul 2>nul || (echo Python 3.11 이상을 설치해 주세요. & pause & exit /b 1)
if not exist .venv\Scripts\python.exe (
  py -m venv .venv || goto :fail
)
call .venv\Scripts\activate.bat
if not exist .venv\.installed (
  python -m pip install --upgrade pip
  where nvidia-smi >nul 2>nul && pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
  pip install -r requirements.txt || goto :fail
  echo ok> .venv\.installed
)
python download_model.py || goto :fail
python app.py
exit /b 0
:fail
echo 설치에 실패했습니다. 인터넷 연결을 확인한 뒤 다시 실행해 주세요.
pause
exit /b 1
