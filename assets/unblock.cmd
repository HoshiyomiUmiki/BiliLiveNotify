@echo off
setlocal
set "BLN_UNBLOCK_DIR=%~dp0"
echo Removing Windows download block flags (Zone.Identifier) in:
echo   %BLN_UNBLOCK_DIR%
echo.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d = $env:BLN_UNBLOCK_DIR; Get-ChildItem -LiteralPath $d -Recurse -File -Force -ErrorAction SilentlyContinue | Unblock-File -ErrorAction SilentlyContinue; Write-Host 'Done.'"
if errorlevel 1 (
  echo Failed. You can also right-click the downloaded zip - Properties - Unblock - OK, then extract again.
) else (
  echo Done. You can now start BiliLiveNotify.exe.
)
echo.
pause
