# Loads the settings in the workbench config into this session's environment.
# Dot-source it from a PowerShell profile: . <dev-kit>\dotfiles\env.ps1
#
# Config: $env:WORKBENCH_CONF, else $HOME\.claude\workbench.conf.
# Names: the env.example beside this file, or $env:WORKBENCH_EXAMPLE if set
# (the tests use this to point at a fixture).
# NAME_REF lines (secrets) are never exported.
# Values are data: they are assigned as literal text and never run.
# Problems print one line each to stderr. Nothing exits, because an exit in a
# dot-sourced script would close the shell.

function Write-SettingWarning([string]$Message) {
    [Console]::Error.WriteLine("env.ps1: $Message")
}

function Read-SettingLine([string]$Line) {
    # Returns the Name and Value of a NAME=value line, or $null for anything else.
    if ($Line -notmatch '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
        return $null
    }
    $value = $Matches[2]
    if ($value.Length -ge 2 -and (
            ($value[0] -eq '"' -and $value[-1] -eq '"') -or
            ($value[0] -eq "'" -and $value[-1] -eq "'"))) {
        $value = $value.Substring(1, $value.Length - 2)
    }
    return [pscustomobject]@{ Name = $Matches[1]; Value = $value }
}

function Import-WorkbenchEnv([string]$ScriptDir) {
    $conf = if ($env:WORKBENCH_CONF) { $env:WORKBENCH_CONF } else { Join-Path (Join-Path $HOME '.claude') 'workbench.conf' }
    $example = if ($env:WORKBENCH_EXAMPLE) { $env:WORKBENCH_EXAMPLE } else { Join-Path $ScriptDir 'env.example' }

    if (-not (Test-Path -LiteralPath $example -PathType Leaf)) {
        Write-SettingWarning "no env.example found (set WORKBENCH_EXAMPLE), no settings loaded"
        return
    }
    if (-not (Test-Path -LiteralPath $conf -PathType Leaf)) {
        Write-SettingWarning "$conf not found, no settings loaded"
        return
    }

    $listed = @{}
    foreach ($line in Get-Content -LiteralPath $example) {
        $setting = Read-SettingLine $line
        if ($setting) { $listed[$setting.Name] = $true }
    }

    $present = @{}
    foreach ($line in Get-Content -LiteralPath $conf) {
        $setting = Read-SettingLine $line
        if (-not $setting) { continue }
        $present[$setting.Name] = $true
        if ($setting.Name.EndsWith('_REF')) { continue }
        if (-not $listed.ContainsKey($setting.Name)) {
            Write-SettingWarning "$($setting.Name) in $conf is not in $example"
            continue
        }
        Set-Item -LiteralPath "Env:$($setting.Name)" -Value $setting.Value
    }

    foreach ($name in $listed.Keys) {
        if ($name.EndsWith('_REF') -or $present.ContainsKey($name)) { continue }
        Write-SettingWarning "$name is not set in $conf"
    }
}

Import-WorkbenchEnv -ScriptDir $PSScriptRoot
Remove-Item -Path Function:Import-WorkbenchEnv, Function:Read-SettingLine, Function:Write-SettingWarning
