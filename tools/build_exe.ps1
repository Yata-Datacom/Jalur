# 构建 Jalur.exe（onefile：server+web 启动器）并报告体积与 SHA256
# 用法：powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

python -m PyInstaller Jalur.spec --noconfirm
if ($LASTEXITCODE -ne 0) { throw "pyinstaller 构建失败" }

$exe = "dist\Jalur.exe"
if (-not (Test-Path $exe)) { throw "未生成 $exe" }

$size = [math]::Round((Get-Item $exe).Length / 1MB, 1)
$hash = (Get-FileHash $exe -Algorithm SHA256).Hash
"{0}  {1}  ({2} MB)" -f $hash, $exe, $size
$hash | Out-File -FilePath "dist\SHA256SUMS.txt" -Encoding ascii
"SHA256 已写入 dist\SHA256SUMS.txt"