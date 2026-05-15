@echo off
chcp 65001 >nul
title TrendRadar - Port 3334

:: 切换到脚本所在的目录（确保 main.py 路径正确）
cd /d "%~dp0"
:: 方式一：直接使用 streamlit 命令（需要已安装 streamlit 并加入 PATH）
python -m trendradar


:: 如果运行报错，提示未找到 streamlit，请先执行：pip install streamlit

pause