# Derler ve oyuna kurar. Asıl kod (DynamicAbility.Logic.bin) oyun açıkken de kopyalanabilir: yükleyici dosya
# değişince eklenti boştayken yeni sürümü yükler. Yükleyici (DynamicAbility.dll) yalnızca oyun kapalıyken kopyalanır.
param([string]$GameDir = "C:\Program Files (x86)\Steam\steamapps\common\Football Manager 27")
$ErrorActionPreference = "Stop"
$dotnet = "C:\Program Files\dotnet\dotnet.exe"
$root = Split-Path $PSScriptRoot -Parent
$target = Join-Path $GameDir "BepInEx\plugins\DynamicAbility"

& $dotnet build (Join-Path $root "src\DynamicAbility") -c Release -p:GameDir="$GameDir" -v q -nologo
if ($LASTEXITCODE -ne 0) { throw "Asıl kod derlenemedi." }
& $dotnet build (Join-Path $root "src\DynamicAbility.Loader") -c Release -p:GameDir="$GameDir" -v q -nologo
if ($LASTEXITCODE -ne 0) { throw "Yükleyici derlenemedi." }

New-Item -ItemType Directory -Force $target | Out-Null
$logic = Join-Path $root "src\DynamicAbility\bin\Release\net6.0\DynamicAbility.Logic.dll"
$tmp = Join-Path $target "DynamicAbility.Logic.bin.tmp"
Copy-Item $logic $tmp -Force
Move-Item $tmp (Join-Path $target "DynamicAbility.Logic.bin") -Force   # tek adımda değişsin (yarım dosya yüklenmesin)
Write-Output "Asıl kod kopyalandı: DynamicAbility.Logic.bin"

$loader = Join-Path $root "src\DynamicAbility.Loader\bin\Release\net6.0\DynamicAbility.dll"
$installed = Join-Path $target "DynamicAbility.dll"
$same = (Test-Path $installed) -and ((Get-FileHash $installed).Hash -eq (Get-FileHash $loader).Hash)
if ($same) { Write-Output "Yükleyici zaten güncel." }
elseif (Get-Process fm -ErrorAction SilentlyContinue) { Write-Output "Yükleyici farklı ama oyun açık: oyun kapanınca yeniden çalıştır." }
else { Copy-Item $loader $installed -Force; Write-Output "Yükleyici kopyalandı: DynamicAbility.dll" }
