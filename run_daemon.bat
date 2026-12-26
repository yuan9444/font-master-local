@echo off
rem 常驻模式：按 config.json 的 sync_interval 分钟循环同步，关闭窗口即停止
cd /d "%~dp0"
set PYTHONPATH=%~dp0
if not exist data mkdir data
python -m src.sync_loop >> data\sync.log 2>&1
pause
