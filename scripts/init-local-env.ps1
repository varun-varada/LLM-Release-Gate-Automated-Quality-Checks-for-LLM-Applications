$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$settings = Join-Path $project '.history.env'

if (Test-Path -LiteralPath $settings -PathType Leaf) {
  Write-Output 'Local PostgreSQL settings already exist.'
  return
}

$projectName = if ($env:COMPOSE_PROJECT_NAME) { $env:COMPOSE_PROJECT_NAME } else { 'llm-release-gate' }
$existing = docker ps --all --quiet --filter "label=com.docker.compose.project=$projectName" --filter "label=com.docker.compose.service=db"
if ($LASTEXITCODE -ne 0) { throw 'Docker must be running to initialize local settings.' }
if (@($existing).Count -gt 1) { throw 'More than one local PostgreSQL container matched this project.' }

if ($existing) {
  $configuration = docker inspect --format '{{json .Config.Env}}' $existing | ConvertFrom-Json
  if ($LASTEXITCODE -ne 0) { throw 'Could not read the existing local PostgreSQL configuration.' }
  $passwordEntry = @($configuration | Where-Object { $_ -match '^POSTGRES_PASSWORD=[A-Za-z0-9_-]+$' })
  if ($passwordEntry.Count -ne 1) { throw 'Could not recover the password for the existing local database.' }
  $password = $passwordEntry[0].Substring('POSTGRES_PASSWORD='.Length)
} else {
  $random = [Security.Cryptography.RandomNumberGenerator]::Create()
  try {
    $bytes = New-Object byte[] 24
    $random.GetBytes($bytes)
    $password = [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
  } finally { $random.Dispose() }
}

try {
  $stream = [IO.File]::Open($settings, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
  try {
    $data = [Text.Encoding]::UTF8.GetBytes("HISTORY_DB_PASSWORD=$password`n")
    $stream.Write($data, 0, $data.Length)
  } finally { $stream.Dispose() }
} catch [IO.IOException] {
  if (-not (Test-Path -LiteralPath $settings -PathType Leaf)) { throw }
}
Write-Output 'Local PostgreSQL settings are ready.'
