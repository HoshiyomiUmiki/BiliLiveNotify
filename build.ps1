# -*- coding: utf-8 -*-
# 重新构建 BiliLiveNotify.exe。在项目根目录运行：
#   .\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
#   powershell -ExecutionPolicy Bypass -File .\build.ps1
param(
    [switch]$SkipTests
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$appVersion = "1.1.7"
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    throw "找不到构建虚拟环境：$py。请先创建 .venv 并安装 requirements-build.txt。"
}
if (-not $SkipTests) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $py -X utf8 -m unittest discover -s tests -v
    $testExit = $LASTEXITCODE
    $ErrorActionPreference = $previous
    if ($testExit -ne 0) { throw "测试未通过，已停止打包。" }
}
& $py -m PyInstaller --noconfirm --clean --onefile --windowed `
    --runtime-tmpdir "." `
    --name BiliLiveNotify `
    --icon (Join-Path $root "assets\app.ico") `
    --version-file (Join-Path $root "version_info.txt") `
    (Join-Path $root "main.py")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 构建失败。" }
& $py -m PyInstaller --noconfirm --clean --onedir --windowed `
    --name BiliLiveNotify `
    --icon (Join-Path $root "assets\app.ico") `
    --version-file (Join-Path $root "version_info.txt") `
    --distpath (Join-Path $root "dist-portable") `
    --workpath (Join-Path $root "build-portable") `
    --specpath (Join-Path $root "build-portable") `
    (Join-Path $root "main.py")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 便携版构建失败。" }

# 可选：如果提供了受信任的 Authenticode 代码签名证书，则给两个 EXE 签名。
# 不提供时照常构建未签名版；不会使用自签名证书冒充受信任签名。
$signTool = $env:BILI_SIGNTOOL
$signPfx = $env:BILI_SIGN_PFX
if ($signTool -and $signPfx -and (Test-Path $signTool) -and (Test-Path $signPfx)) {
    $signPassword = $env:BILI_SIGN_PASSWORD
    foreach ($signFile in @(
        (Join-Path $root "dist\BiliLiveNotify.exe"),
        (Join-Path $root "dist-portable\BiliLiveNotify\BiliLiveNotify.exe")
    )) {
        $signArgs = @("sign", "/fd", "SHA256", "/tr", "http://timestamp.digicert.com", "/td", "SHA256", "/f", $signPfx)
        if ($signPassword) { $signArgs += @("/p", $signPassword) }
        $signArgs += $signFile
        & $signTool @signArgs
        if ($LASTEXITCODE -ne 0) { throw "Authenticode 签名失败：$signFile" }
    }
    Write-Host "已使用配置的证书完成 Authenticode 签名。"
} else {
    Write-Host "未配置 BILI_SIGNTOOL / BILI_SIGN_PFX，按未签名版发布（Windows SmartScreen 可能提示）。"
}

New-Item -ItemType Directory -Force -Path (Join-Path $root "release") | Out-Null
Copy-Item (Join-Path $root "dist\BiliLiveNotify.exe") (Join-Path $root "release\BiliLiveNotify.exe") -Force
Copy-Item (Join-Path $root "README.md") (Join-Path $root "release\README.md") -Force
Copy-Item (Join-Path $root "assets\unblock.cmd") (Join-Path $root "release\首次使用-解除Windows拦截.cmd") -Force
$portableDir = Join-Path $root "release\BiliLiveNotify-portable"
if (Test-Path $portableDir) { Remove-Item $portableDir -Recurse -Force }
Copy-Item (Join-Path $root "dist-portable\BiliLiveNotify") $portableDir -Recurse -Force
Copy-Item (Join-Path $root "README.md") (Join-Path $portableDir "README.md") -Force
Copy-Item (Join-Path $root "assets\unblock.cmd") (Join-Path $portableDir "首次使用-解除Windows拦截.cmd") -Force

# 有些工作区/沙箱目录带 Low Mandatory Level 标签，生成出来的 exe 会继承该标签。
# 这样的 exe 即使从资源管理器启动，进程也会是低完整性，Windows 会拒绝托盘图标注册
#（Win32 错误 5）。发布前显式把 EXE 标成 Medium，避免把构建目录的权限标签带入发布物。
$icacls = Join-Path $env:SystemRoot "System32\icacls.exe"
foreach ($labelExe in @(
    (Join-Path $root "release\BiliLiveNotify.exe"),
    (Join-Path $portableDir "BiliLiveNotify.exe")
)) {
    & $icacls $labelExe /setintegritylevel Medium | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "设置文件完整性级别失败：$labelExe" }
}
$hash = (Get-FileHash (Join-Path $root "release\BiliLiveNotify.exe") -Algorithm SHA256).Hash
$portableHash = (Get-FileHash (Join-Path $portableDir "BiliLiveNotify.exe") -Algorithm SHA256).Hash
@(
    "$hash  BiliLiveNotify.exe",
    "$portableHash  BiliLiveNotify-portable\BiliLiveNotify.exe"
) | Set-Content -Encoding ASCII (Join-Path $root "release\SHA256.txt")
$zip = Join-Path $root "release\BiliLiveNotify-v$appVersion-win64.zip"
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path @(
    (Join-Path $root "release\BiliLiveNotify.exe"),
    (Join-Path $root "release\README.md"),
    (Join-Path $root "release\首次使用-解除Windows拦截.cmd"),
    (Join-Path $root "release\SHA256.txt")
) -DestinationPath $zip -Force
$portableZip = Join-Path $root "release\BiliLiveNotify-v$appVersion-win64-portable.zip"
if (Test-Path $portableZip) { Remove-Item $portableZip -Force }
Compress-Archive -Path $portableDir -DestinationPath $portableZip -CompressionLevel Optimal -Force
Write-Host ""
Write-Host "构建完成："
Write-Host "  EXE : $(Join-Path $root 'release\BiliLiveNotify.exe')"
Write-Host "  便携: $portableDir"
Write-Host "  ZIP : $zip"
Write-Host "  便携ZIP : $portableZip"
Write-Host "  SHA256: $hash"
