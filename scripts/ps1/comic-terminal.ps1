# Windows Terminal: Comic Mono font, the purple sketchbook colors, and WSL as
# the profile every new window opens. Matches scripts/bash/comic-terminal.sh
# on the Mac. Also makes WSL2 the default WSL version.
#
# Run from Windows PowerShell or pwsh:
#   powershell -ExecutionPolicy Bypass -File <dev-kit>\scripts\ps1\comic-terminal.ps1
# -SettingsPath points at a settings.json directly; -SkipSystem skips the font
# install and the wsl calls (for testing the settings edit anywhere).
# Undo: the script backs settings.json up beside itself first.
param(
    [string]$SettingsPath,
    [switch]$SkipSystem
)
$ErrorActionPreference = 'Stop'

$kit = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$schemeName = 'Purple Sketchbook'

function Set-Prop($obj, [string]$name, $value) {
    if ($obj.PSObject.Properties.Name -contains $name) { $obj.$name = $value }
    else { $obj | Add-Member -NotePropertyName $name -NotePropertyValue $value }
}

# 1. Fonts, installed for this user only (no admin needed).
if (-not $SkipSystem) {
    $fontDir = Join-Path $env:LOCALAPPDATA 'Microsoft\Windows\Fonts'
    New-Item -ItemType Directory -Force -Path $fontDir | Out-Null
    $reg = 'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Fonts'
    $fonts = @{ 'ComicMono.ttf' = 'Comic Mono (TrueType)'; 'ComicMono-Bold.ttf' = 'Comic Mono Bold (TrueType)' }
    foreach ($file in $fonts.Keys) {
        $dest = Join-Path $fontDir $file
        Copy-Item -Force (Join-Path $kit "fonts\comic-mono\$file") $dest
        New-ItemProperty -Path $reg -Name $fonts[$file] -Value $dest -PropertyType String -Force | Out-Null
    }
    Write-Host 'Comic Mono installed for this user.'
}

# 2. Find Windows Terminal's settings (Store, Preview, or unpackaged install).
if (-not $SettingsPath) {
    $candidates = @(
        "$env:LOCALAPPDATA\Packages\Microsoft.WindowsTerminal_8wekyb3d8bbwe\LocalState\settings.json",
        "$env:LOCALAPPDATA\Packages\Microsoft.WindowsTerminalPreview_8wekyb3d8bbwe\LocalState\settings.json",
        "$env:LOCALAPPDATA\Microsoft\Windows Terminal\settings.json"
    )
    $SettingsPath = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $SettingsPath) { throw 'Windows Terminal settings.json not found. Open Windows Terminal once so it writes one, then rerun.' }
}
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
Copy-Item $SettingsPath "$SettingsPath.bak-$stamp"
Write-Host "Backed up $SettingsPath"

# Windows PowerShell 5.1 cannot parse comments, so drop whole-line // comments.
$text = (Get-Content -Raw $SettingsPath) -split "`n" | Where-Object { $_.TrimStart() -notmatch '^//' }
$settings = ($text -join "`n") | ConvertFrom-Json

# 3. The color scheme, the same plum, lavender and purple as the Mac.
$scheme = [pscustomobject]@{
    name = $schemeName
    background = '#1A1522'; foreground = '#EFE8FA'; cursorColor = '#7C4DCC'; selectionBackground = '#4A3A66'
    black = '#1A1522'; red = '#E0637A'; green = '#7BC98A'; yellow = '#E8C06A'
    blue = '#8A9BF0'; purple = '#B98AF0'; cyan = '#7FCFD9'; white = '#D9CFEA'
    brightBlack = '#6B5F80'; brightRed = '#F08A9C'; brightGreen = '#9ADBA6'; brightYellow = '#F2D58F'
    brightBlue = '#A9B6F7'; brightPurple = '#CFA9F7'; brightCyan = '#A0E0E8'; brightWhite = '#FFFFFF'
}
$schemes = @($settings.schemes | Where-Object { $_ -and $_.name -ne $schemeName }) + $scheme
Set-Prop $settings 'schemes' $schemes

# 4. Font and scheme on every profile, through profiles.defaults.
if ($settings.profiles -is [array]) {
    Set-Prop $settings 'profiles' ([pscustomobject]@{ defaults = [pscustomobject]@{}; list = $settings.profiles })
}
if (-not $settings.profiles.defaults) { Set-Prop $settings.profiles 'defaults' ([pscustomobject]@{}) }
$defaults = $settings.profiles.defaults
if (-not $defaults.font) { Set-Prop $defaults 'font' ([pscustomobject]@{}) }
Set-Prop $defaults.font 'face' 'Comic Mono'
Set-Prop $defaults 'colorScheme' $schemeName

# 5. WSL opens in every new window: its profile becomes the default.
$wsl = @($settings.profiles.list | Where-Object {
    ($_.source -in 'Windows.Terminal.Wsl', 'Microsoft.WSL' -or $_.commandline -match 'wsl') -and
    -not $_.hidden -and $_.name -notmatch '^docker-desktop'
}) | Select-Object -First 1
if ($wsl) {
    Set-Prop $settings 'defaultProfile' $wsl.guid
    Write-Host "Default profile is now '$($wsl.name)'."
} else {
    Write-Warning 'No WSL profile found in Windows Terminal. Install a distro (wsl --install), open Terminal once, then rerun.'
}

$json = $settings | ConvertTo-Json -Depth 32
[IO.File]::WriteAllText($SettingsPath, $json, (New-Object Text.UTF8Encoding $false))
Write-Host "Windows Terminal is on Comic Mono with the '$schemeName' colors."

# 6. WSL2 as the default, and a warning for any distro still on WSL1.
if (-not $SkipSystem) {
    wsl.exe --set-default-version 2 | Out-Null
    $rows = (wsl.exe -l -v) -replace "`0", '' | Select-Object -Skip 1 | Where-Object { $_.Trim() }
    foreach ($row in $rows) {
        $cols = $row.Trim().TrimStart('*').Trim() -split '\s+'
        if ($cols.Count -ge 3 -and $cols[0] -notmatch '^docker-desktop' -and $cols[-1] -eq '1') {
            Write-Warning "$($cols[0]) is still on WSL1. Convert it (takes a few minutes): wsl --set-version $($cols[0]) 2"
        }
    }
    Write-Host 'WSL2 is the default WSL version.'
}
