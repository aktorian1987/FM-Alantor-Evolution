# Sürükle-bırak yayın paketi (08.12.2026; kullanıcı: "sürükle bırak yapalım, exe'yi açmak zorunda olmasın").
# Çıktı: dist\FMDY-<sürüm>.zip; içi FM klasörüne (fm.exe'nin yanına) olduğu gibi bırakılır:
#   winhttp.dll, doorstop_config.ini, .doorstop_version, dotnet\, BepInEx\core\, BepInEx\config\BepInEx.cfg,
#   BepInEx\plugins\DynamicAbility\ (yükleyici, asıl kod, FMDY.exe .NET'i içinde) + INSTALL.txt ve lisanslar.
# BepInEx dosyaları bu bilgisayardaki değiştirilmemiş be.793 kurulumundan alınır; oyunun ürettiği interop/unity-libs/cache
# ve FMDY verisi (BepInEx\DynamicAbility) pakete girmez.
param([string]$GameDir = "C:\Program Files (x86)\Steam\steamapps\common\Football Manager 27", [string]$Version = (Get-Date -Format "yyyy.MM.dd"))
$ErrorActionPreference = "Stop"
$dotnet = "C:\Program Files\dotnet\dotnet.exe"
$root = Split-Path $PSScriptRoot -Parent
$stage = Join-Path $root "dist\FMDY-$Version"
$zip = Join-Path $root "dist\FMDY-$Version.zip"
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force -Confirm:$false }
if (Test-Path $zip) { Remove-Item $zip -Force -Confirm:$false }

# 1) Eklenti
& $dotnet build (Join-Path $root "src\DynamicAbility") -c Release -p:GameDir="$GameDir" -v q -nologo
if ($LASTEXITCODE -ne 0) { throw "Asıl kod derlenemedi." }
& $dotnet build (Join-Path $root "src\DynamicAbility.Loader") -c Release -p:GameDir="$GameDir" -v q -nologo
if ($LASTEXITCODE -ne 0) { throw "Yükleyici derlenemedi." }
$plug = Join-Path $stage "BepInEx\plugins\DynamicAbility"
New-Item -ItemType Directory -Force $plug | Out-Null
Copy-Item (Join-Path $root "src\DynamicAbility\bin\Release\net6.0\DynamicAbility.Logic.dll") (Join-Path $plug "DynamicAbility.Logic.bin")
Copy-Item (Join-Path $root "src\DynamicAbility.Loader\bin\Release\net6.0\DynamicAbility.dll") (Join-Path $plug "DynamicAbility.dll")

# 2) Uygulama: .NET'i içinde (kullanıcı ayrıca bir şey kurmaz), tek dosya, sıkıştırılmış
$appOut = Join-Path $root "dist\app-tmp"
& $dotnet publish (Join-Path $root "src\DynamicAbility.App\DynamicAbility.App.csproj") -c Release -r win-x64 --self-contained true `
    -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:EnableCompressionInSingleFile=true -p:DebugType=none -o $appOut | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Uygulama derlenemedi." }
Copy-Item (Join-Path $appOut "FMDY.exe") $plug
Remove-Item $appOut -Recurse -Force -Confirm:$false

# 3) BepInEx (değiştirilmemiş be.793)
foreach ($f in "winhttp.dll", "doorstop_config.ini", ".doorstop_version") { Copy-Item (Join-Path $GameDir $f) $stage }
Copy-Item (Join-Path $GameDir "dotnet") (Join-Path $stage "dotnet") -Recurse
New-Item -ItemType Directory -Force (Join-Path $stage "BepInEx\config") | Out-Null
Copy-Item (Join-Path $GameDir "BepInEx\core") (Join-Path $stage "BepInEx\core") -Recurse
Copy-Item (Join-Path $GameDir "BepInEx\config\BepInEx.cfg") (Join-Path $stage "BepInEx\config\BepInEx.cfg")

# 4) Rehber ve lisanslar
Copy-Item (Join-Path $root "packaging\INSTALL.txt") (Join-Path $stage "FMDY-INSTALL.txt")
Copy-Item (Join-Path $root "LICENSE-GPL-3.0.txt") (Join-Path $stage "FMDY-LICENSE-GPL-3.0.txt")
Copy-Item (Join-Path $root "THIRD-PARTY-SeasonReview-LICENSE.txt") (Join-Path $stage "FMDY-THIRD-PARTY-SeasonReview-LICENSE.txt")
Copy-Item (Join-Path $root "packaging\LICENSE-BepInEx-LGPL-2.1.txt") (Join-Path $stage "FMDY-LICENSE-BepInEx-LGPL-2.1.txt")

# Paket asla kişisel ayar/veri içermesin
$bad = Get-ChildItem $stage -Recurse -File | ? { $_.Name -match 'local\.dynamicability|\.log$|kariyerler|careers\.txt|durum-|state-|oneriler-|decisions-|live-status' }
if ($bad) { throw "Pakette olmaması gereken dosya: $($bad.FullName -join ', ')" }

# ZipFile (Compress-Archive değil): gizli/nokta ile başlayan dosyaları da alır, yollar '/' ile yazılır.
Add-Type -AssemblyName System.IO.Compression.FileSystem
# Windows PowerShell 5.1'in .NET Framework'ü CreateFromDirectory'de '\' yazıyor (7-Zip ve bazı araçlar uyarır) -> girişler tek tek.
$z = [IO.Compression.ZipFile]::Open($zip, "Create")
foreach ($f in Get-ChildItem $stage -Recurse -File -Force) {
    $rel = $f.FullName.Substring($stage.Length + 1).Replace('\', '/')
    [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($z, $f.FullName, $rel, [IO.Compression.CompressionLevel]::Optimal) | Out-Null
}
$z.Dispose()
$z = [IO.Compression.ZipFile]::OpenRead($zip)
$names = $z.Entries | % FullName
$z.Dispose()
foreach ($must in "winhttp.dll", ".doorstop_version", "doorstop_config.ini", "BepInEx/plugins/DynamicAbility/FMDY.exe", "BepInEx/plugins/DynamicAbility/DynamicAbility.dll", "BepInEx/plugins/DynamicAbility/DynamicAbility.Logic.bin", "BepInEx/core/BepInEx.Unity.IL2CPP.dll", "dotnet/coreclr.dll") {
    if (-not ($names -contains $must)) { throw "Zip'te eksik: $must" }
}
"Paket: $zip ({0:N1} MB, {1} dosya)" -f ((Get-Item $zip).Length / 1MB), (Get-ChildItem $stage -Recurse -File -Force).Count
