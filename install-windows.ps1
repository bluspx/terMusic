<#
.SYNOPSIS
    terMusic Windows Installer (Windows 10 / Windows 11).

.DESCRIPTION
    Installs terMusic into an isolated virtual environment under
    %LOCALAPPDATA%\terMusic\venv, links a launcher at
    %LOCALAPPDATA%\terMusic\bin\termusic.cmd, and adds it to User PATH.

.EXAMPLE
    .\install-windows.ps1
    .\install-windows.ps1 -Dev
    .\install-windows.ps1 -Uninstall
#>

[CmdletBinding()]
param(
    [switch]$Dev,
    [switch]$NoSysDeps,
    [switch]$Yes,
    [switch]$Uninstall,
    [switch]$Help
)

$ErrorActionPreference = "Stop"

if ($Help) {
    Write-Host @"
Usage: .\install-windows.ps1 [OPTIONS]

Options:
  -Dev         Install in editable/development mode (-e)
  -NoSysDeps   Skip installing Python via winget if missing
  -Yes         Non-interactive mode
  -Uninstall   Remove terMusic venv and launcher
  -Help        Show this help message
"@
    exit 0
}

function Write-Log([string]$Msg)  { Write-Host "[terMusic] $Msg" }
function Write-Warn([string]$Msg) { Write-Warning "[terMusic] $Msg" }

$RepoDir  = Split-Path -Parent $MyInvocation.MyCommand.Path
$BaseDir  = Join-Path $env:LOCALAPPDATA "terMusic"
$VenvDir  = Join-Path $BaseDir "venv"
$BinDir   = Join-Path $BaseDir "bin"
$CmdLink  = Join-Path $BinDir "termusic.cmd"

if ($Uninstall) {
    Write-Log "Removing terMusic..."
    if (Test-Path $CmdLink) { Remove-Item -Force $CmdLink }
    if (Test-Path $VenvDir) { Remove-Item -Recurse -Force $VenvDir }
    Write-Log "Removed $CmdLink and $VenvDir."
    exit 0
}

function Find-Python310 {
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($ver in @("-3.13", "-3.12", "-3.11", "-3.10", "-3")) {
            try {
                $p = & py $ver -c "import sys; print(sys.executable)" 2>$null
                if ($LASTEXITCODE -eq 0 -and $p) { $candidates += $p.Trim() }
            } catch {}
        }
    }
    foreach ($cmd in @("python", "python3")) {
        $found = Get-Command $cmd -ErrorAction SilentlyContinue
        if ($found) { $candidates += $found.Source }
    }

    foreach ($exe in $candidates) {
        if (-not $exe -or -not (Test-Path $exe)) { continue }
        try {
            & $exe -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
            if ($LASTEXITCODE -eq 0) { return $exe }
        } catch {}
    }
    return $null
}

$PythonBin = Find-Python310

if (-not $PythonBin -and -not $NoSysDeps) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Log "Python >= 3.10 not found. Installing Python 3.12 via winget..."
        $wingetArgs = @("install", "-e", "--id", "Python.Python.3.12", "--scope", "user")
        if ($Yes) {
            $wingetArgs += @("--accept-package-agreements", "--accept-source-agreements")
        }
        & winget @wingetArgs
        # Refresh PATH for current session
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
        $PythonBin = Find-Python310
    }
}

if (-not $PythonBin) {
    throw "Python >= 3.10 not found. Install Python 3.12 from https://www.python.org/downloads/ (or via winget) and re-run."
}

$PyVer = (& $PythonBin --version 2>&1)
Write-Log "Using Python: $PythonBin ($PyVer)"

Write-Log "Creating virtual environment at $VenvDir..."
New-Item -ItemType Directory -Force -Path $BaseDir, $BinDir | Out-Null
& $PythonBin -m venv $VenvDir

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$VenvPip    = Join-Path $VenvDir "Scripts\pip.exe"
$VenvExe    = Join-Path $VenvDir "Scripts\termusic.exe"

Write-Log "Installing terMusic dependencies..."
& $VenvPython -m pip install --upgrade pip | Out-Null
if ($Dev) {
    & $VenvPip install -e $RepoDir
} else {
    & $VenvPip install --upgrade $RepoDir
}

$LauncherBody = "@echo off`r`n`"$VenvExe`" %*`r`n"
Set-Content -Path $CmdLink -Value $LauncherBody -Encoding ASCII
Write-Log "Installed launcher at $CmdLink"

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
$PathParts = @()
if ($UserPath) {
    $PathParts = $UserPath -split ";" | Where-Object { $_ -and $_.Trim() -ne "" }
}
if ($PathParts -notcontains $BinDir) {
    $NewPath = ($PathParts + $BinDir) -join ";"
    [Environment]::SetEnvironmentVariable("Path", $NewPath, "User")
    $env:Path = "$BinDir;$env:Path"
    Write-Log "Added $BinDir to your User PATH (restart open terminals if 'termusic' is not immediately recognized)."
}

Write-Log "Done! Recommended terminal: Windows Terminal. Launch with: termusic"
