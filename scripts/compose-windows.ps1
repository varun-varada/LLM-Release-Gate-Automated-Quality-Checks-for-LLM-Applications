param([switch]$Test)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
& (Join-Path $PSScriptRoot 'init-local-env.ps1')
$historySettings = Join-Path $project '.history.env'
$stage = Join-Path $env:TEMP ('llm-release-gate-build-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $stage | Out-Null
$backend = 'Dockerfile', 'compose.yaml', 'pyproject.toml', 'README.md', '.dockerignore', '.github',
  'release_gate', 'tests', 'datasets', 'baselines', 'calibration', 'gate.yaml'
foreach ($item in $backend) {
  Copy-Item -LiteralPath (Join-Path $project $item) -Destination $stage -Recurse
}
$frontendStage = Join-Path $stage 'frontend'
New-Item -ItemType Directory -Path $frontendStage | Out-Null
foreach ($item in @('package.json', 'package-lock.json', 'index.html', 'tsconfig.json', 'vite.config.ts', 'eslint.config.js', 'src')) {
  Copy-Item -LiteralPath (Join-Path (Join-Path $project 'frontend') $item) -Destination $frontendStage -Recurse
}
Push-Location -LiteralPath $stage
try {
  if ($Test) {
    docker compose --env-file $historySettings --profile test build test
  } else {
    docker compose --env-file $historySettings build app
  }
  if ($LASTEXITCODE -ne 0) { throw 'Docker image build failed' }
} finally { Pop-Location }

Push-Location -LiteralPath $project
try {
  if ($Test) {
    docker compose --env-file $historySettings run --rm test
  } else {
    docker compose --env-file $historySettings up -d --no-build --wait
  }
  if ($LASTEXITCODE -ne 0) { throw 'Docker Compose did not complete successfully' }
} finally { Pop-Location }
