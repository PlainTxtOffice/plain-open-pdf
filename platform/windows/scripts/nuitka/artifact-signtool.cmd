@echo off
pwsh -NoProfile -ExecutionPolicy Bypass -File "%~dp0ArtifactSignTool.ps1" %*
exit /b %ERRORLEVEL%
