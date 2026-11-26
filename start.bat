@echo off
chcp 65001 >nul
cd /d %~dp0
echo ============================================
echo   A股短线智能选股平台
echo ============================================
echo.
echo 检查 Python 环境...
python --version
if errorlevel 1 (
    echo [错误] 未找到 Python，请先安装 Python 3.9+
    pause
    exit /b 1
)

echo.
echo 检查依赖...
python -c "import flask, flask_cors" 2>nul
if errorlevel 1 (
    echo 正在安装依赖...
    pip install -r requirements.txt
)

echo.
echo 检查 iFinD 技能...
if not exist "%USERPROFILE%\.workbuddy\skills\ifind-finance-data\scripts\call-node.js" (
    echo [警告] 未找到 iFinD 技能脚本，请先安装 ifind-finance-data skill
)

echo.
echo 启动服务，浏览器访问 http://127.0.0.1:58080
echo 按 Ctrl+C 停止服务
echo.
python backend\app.py
pause
