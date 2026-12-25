# FMDY yönetim uygulamasını tek dosya EXE olarak "Uygulama" klasörüne çıkarır ve masaüstüne kısayol koyar.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$out = Join-Path $root "Uygulama"
& "C:\Program Files\dotnet\dotnet.exe" publish (Join-Path $root "src\DynamicAbility.App\DynamicAbility.App.csproj") -c Release -r win-x64 --self-contained false -p:PublishSingleFile=true -p:DebugType=none -o $out | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Uygulama derlenemedi." }
$exe = Join-Path $out "FMDY.exe"
$lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "FMDY.lnk"
$sh = New-Object -ComObject WScript.Shell
$s = $sh.CreateShortcut($lnk); $s.TargetPath = $exe; $s.WorkingDirectory = $out; $s.IconLocation = "$exe,0"; $s.Description = "FMDY — FM Dinamik Yetenek"; $s.Save()
foreach ($n in "Dinamik Yetenek.lnk", "FMDY by oco.lnk") { $old = Join-Path ([Environment]::GetFolderPath("Desktop")) $n; if (Test-Path $old) { Remove-Item $old -Confirm:$false } }
$oldExe = Join-Path $out "DinamikYetenek.exe"; if (Test-Path $oldExe) { Remove-Item $oldExe -Confirm:$false }
"Uygulama: $exe"
"Kısayol: $lnk"