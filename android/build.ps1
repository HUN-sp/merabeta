# Builds the Android helper APK. Tools live OUTSIDE the OneDrive folder (see docs/PROGRESS.md).
#   powershell -File android\build.ps1            builds the debug APK
#   powershell -File android\build.ps1 -Install   also installs it on the phone plugged in by USB (adb)
param([switch]$Install)
$tools = if ($env:MERABETA_ANDROID_TOOLS) { $env:MERABETA_ANDROID_TOOLS } else { Join-Path $HOME "Android" }
$jdk = Get-ChildItem "$tools\jdk17" -Directory | Select-Object -First 1
$gradle = Get-ChildItem "$tools\gradle" -Directory | Select-Object -First 1
$env:JAVA_HOME = $jdk.FullName
$env:ANDROID_HOME = "$tools\sdk"
$env:ANDROID_SDK_ROOT = "$tools\sdk"
$env:MERABETA_ANDROID_BUILD = "$tools\build"
$env:PATH = "$($jdk.FullName)\bin;$tools\sdk\platform-tools;$env:PATH"
Push-Location $PSScriptRoot
try {
    & "$($gradle.FullName)\bin\gradle.bat" --no-daemon -q assembleDebug
    if ($LASTEXITCODE -ne 0) { throw "Gradle build failed" }
    $apk = Get-ChildItem "$tools\build\app" -Recurse -Filter "app-debug.apk" | Select-Object -First 1
    Write-Host "APK: $($apk.FullName)"
    if ($Install) { & adb install -r $apk.FullName }
} finally { Pop-Location }
