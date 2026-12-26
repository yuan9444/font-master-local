@echo off
rem 跑一轮增量同步：拉取新数据 -> 语种检测 -> 看图打标 -> 回写飞书，结束后退出
cd /d "%~dp0"
set PYTHONPATH=%~dp0
if not exist data mkdir data
python -m src.sync_loop --once >> data\sync.log 2>&1
