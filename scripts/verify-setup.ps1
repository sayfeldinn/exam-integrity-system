# verify-setup.ps1 — M0-28 toolchain + port check (Windows PowerShell 5+).
# Usage: powershell -ExecutionPolicy Bypass -File scripts\verify-setup.ps1
# Exit 0 when all required checks pass, 1 otherwise. Missing infra\.env is a
# warning (run this before `Copy-Item infra\.env.example infra\.env`).

$ErrorActionPreference = "SilentlyContinue"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = Split-Path -Parent $ScriptDir
Set-Location $RootDir

$script:Fails = 0
$script:Warns = 0

function Write-Pass([string]$Message) { Write-Host "  [OK]   $Message" }
function Write-Warn([string]$Message) { Write-Host "  [WARN] $Message"; $script:Warns++ }
function Write-Fail([string]$Message) { Write-Host "  [FAIL] $Message"; $script:Fails++ }

function Compare-VersionAtLeast([string]$Actual, [string]$Minimum) {
  $a = $Actual.TrimStart("v")
  $parts = $a -split "[^0-9]+"
  $ver = $null
  if (-not [version]::TryParse(($parts | Select-Object -First 3) -join ".", [ref]$ver)) {
    $ver = [version]"0.0.0"
  }
  return ($ver -ge [version]$Minimum)
}

function Get-EnvValue([string]$Key, [string]$Default) {
  $envFile = Join-Path $RootDir "infra\.env"
  if (Test-Path $envFile) {
    $line = Get-Content $envFile | Where-Object { $_ -match "^\s*$Key=" } | Select-Object -Last 1
    if ($line) {
      $value = ($line -split "=", 2)[1].Trim().Trim('"')
      if ($value) { return $value }
    }
  }
  return $Default
}

function Test-PortInUse([int]$Port) {
  $listener = $null
  try {
    $listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $Port)
    $listener.Start()
    $listener.Stop()
    return $false
  } catch {
    return $true
  } finally {
    if ($listener) { try { $listener.Stop() } catch {} }
  }
}

Write-Host "Exam Integrity System - setup check (Windows PowerShell $($PSVersionTable.PSVersion))"
Write-Host

# --- Required tools -------------------------------------------------------
Write-Host "Toolchain:"

$nodeCmd = Get-Command node -ErrorAction SilentlyContinue
if ($nodeCmd) {
  $nodeVersion = (& node --version).TrimStart("v")
  if (Compare-VersionAtLeast $nodeVersion "20.0.0") {
    Write-Pass "node v$nodeVersion (>= 20)"
  } else {
    Write-Fail "node v$nodeVersion is too old - need >= 20 (.nvmrc)"
  }
} else {
  Write-Fail "node not found - install Node.js 20+ (.nvmrc)"
}

$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCmd) { $pythonCmd = Get-Command python3 -ErrorAction SilentlyContinue }
if ($pythonCmd) {
  $pyVersion = (& $pythonCmd.Source -c "import sys; print('.'.join(map(str, sys.version_info[:3])))").Trim()
  if (Compare-VersionAtLeast $pyVersion "3.11.0") {
    Write-Pass "$($pythonCmd.Name) $pyVersion (>= 3.11; project pins 3.11.8 via uv)"
  } else {
    Write-Fail "$($pythonCmd.Name) $pyVersion is too old - need >= 3.11 (.python-version 3.11.8)"
  }
} else {
  Write-Fail "python not found - install Python 3.11 and uv"
}

$uvCmd = Get-Command uv -ErrorAction SilentlyContinue
if ($uvCmd) {
  $uvVersion = ((& uv --version) -split "\s+")[1]
  Write-Pass "uv $uvVersion"
} else {
  Write-Warn "uv not found - install uv (https://docs.astral.sh/uv/) for services/api"
}

$gitCmd = Get-Command git -ErrorAction SilentlyContinue
if ($gitCmd) {
  $gitVersion = ((& git --version) -split "\s+")[2]
  if (Compare-VersionAtLeast $gitVersion "2.40.0") {
    Write-Pass "git $gitVersion (>= 2.40)"
  } else {
    Write-Warn "git $gitVersion is older than 2.40 - consider upgrading"
  }
} else {
  Write-Fail "git not found"
}

$dockerCmd = Get-Command docker -ErrorAction SilentlyContinue
if ($dockerCmd) {
  $dockerText = (& docker --version)
  $dockerVersion = "0.0.0"
  if ($dockerText -match "version\s+([0-9]+(\.[0-9]+)*)") { $dockerVersion = $Matches[1] }
  if (Compare-VersionAtLeast $dockerVersion "20.0.0") {
    Write-Pass "docker $dockerVersion (>= 20)"
  } else {
    Write-Fail "docker $dockerVersion is too old - need Docker >= 20"
  }

  $composeOut = (& docker compose version 2>&1)
  if ($LASTEXITCODE -eq 0) {
    Write-Pass "docker compose $($composeOut -replace '^Docker Compose version\s*', '')"
  } else {
    Write-Fail "docker compose plugin not found - install Docker Desktop / docker-compose-plugin"
  }

  & docker info *> $null
  if ($LASTEXITCODE -eq 0) {
    Write-Pass "docker daemon reachable"
  } else {
    Write-Fail "docker daemon not reachable - start Docker Desktop (enable WSL2 integration)"
  }
} else {
  Write-Fail "docker not found - install Docker Desktop >= 20"
}

# --- Env file -------------------------------------------------------------
Write-Host
Write-Host "Environment:"
if (Test-Path (Join-Path $RootDir "infra\.env")) {
  Write-Pass "infra/.env exists"
} else {
  Write-Warn "infra/.env missing - run: Copy-Item infra\.env.example infra\.env (never commit it)"
}

# --- Ports ----------------------------------------------------------------
Write-Host
Write-Host "Ports (read from infra/.env when present):"
$webPort = Get-EnvValue "WEB_PORT" "5173"
$apiPort = Get-EnvValue "API_PORT" "8000"
$postgresPort = Get-EnvValue "POSTGRES_PORT" "5432"

foreach ($entry in @(@("web", $webPort), @("api", $apiPort), @("postgres", $postgresPort))) {
  $name = $entry[0]
  $portText = $entry[1]
  $port = 0
  if (-not [int]::TryParse($portText, [ref]$port)) {
    Write-Fail "$name port '$portText' is not a valid number (check infra/.env)"
    continue
  }
  if (Test-PortInUse $port) {
    Write-Fail "$name port $port is already in use - stop the other process or change the *_PORT in infra/.env"
  } else {
    Write-Pass "$name port $port is free"
  }
}

# --- Summary --------------------------------------------------------------
Write-Host
if ($script:Fails -eq 0) {
  if ($script:Warns -gt 0) {
    Write-Host "Setup check passed with $($script:Warns) warning(s). Next: Copy-Item infra\.env.example infra\.env; docker compose -f infra/docker-compose.yml up --build"
  } else {
    Write-Host "All checks passed. Next: docker compose -f infra/docker-compose.yml up --build"
  }
  exit 0
}

Write-Host "Setup check FAILED: $($script:Fails) required check(s) failed, $($script:Warns) warning(s). Fix the [FAIL] items above."
exit 1
