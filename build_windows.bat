@echo off
chcp 65001 > nul
setlocal
cd /d "%~dp0"
where py >nul 2>nul || (echo Python 3.11 이상을 설치해 주세요. & pause & exit /b 1)
py -m venv .venv || goto :fail
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
where nvidia-smi >nul 2>nul && pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt || goto :fail
echo ok> .venv\.installed
python download_model.py || goto :fail
pyinstaller --noconfirm --clean --onedir --windowed --name "AI손글씨제작" ^
  --collect-all torch --collect-all torchvision --collect-all fontTools --collect-all pymupdf ^
  --add-data "dmfont;dmfont" --add-data "korean-handwriting.pth;." app.py || goto :fail
echo.
echo 완성: dist\AI손글씨제작\AI손글씨제작.exe
explorer "dist\AI손글씨제작"
pause
exit /b 0
:fail
echo 빌드에 실패했습니다.
pause
exit /b 1
