# MuseBridge Studio Windows 一键构建（在 Windows 10/11 构建机以 PowerShell 运行）
# 前置：Python 3.11+、Node 20+、Inno Setup 6（可选，产出安装程序）
# 产出：dist\MuseBridge Studio\MuseBridge Studio.exe 与 dist\installer\*.exe
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "== 1. 前端构建 =="
Set-Location frontend
npm install --no-audit --no-fund
npm run build
Set-Location $Root

Write-Host "== 2. Python 环境 =="
if (-not (Test-Path ".venv-build")) { python -m venv .venv-build }
& .\.venv-build\Scripts\pip.exe install --upgrade pip
& .\.venv-build\Scripts\pip.exe install -r backend\requirements.txt -r desktop\requirements.txt

Write-Host "== 3. 后端测试 =="
Set-Location backend
& ..\.venv-build\Scripts\pip.exe install -r requirements-dev.txt
& ..\.venv-build\Scripts\python.exe -m pytest tests\ -q
Set-Location $Root

Write-Host "== 4. PyInstaller 打包 =="
& .\.venv-build\Scripts\pyinstaller.exe build\musebridge.spec --noconfirm --distpath dist --workpath build\work
if (-not (Test-Path "dist\MuseBridge Studio\MuseBridge Studio.exe")) { throw "exe 未产出" }
Write-Host "exe 已产出：dist\MuseBridge Studio\MuseBridge Studio.exe"

Write-Host "== 5. 安装程序（Inno Setup） =="
$Iscc = Get-Command iscc -ErrorAction SilentlyContinue
if ($Iscc) {
    & $Iscc.Source build\installer.iss
    Write-Host "安装程序已产出：dist\installer\"
} else {
    Write-Warning "未找到 Inno Setup (iscc)，跳过安装程序；可分发 dist\MuseBridge Studio 文件夹（免安装版）"
}
Write-Host "构建完成。"
