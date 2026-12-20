@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=C:\Users\Genshen\AppData\Local\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" app.py
if errorlevel 1 pause
