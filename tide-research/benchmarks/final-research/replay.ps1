# Run in a new PowerShell process with the preinstalled Python dependencies.
param([Parameter(Mandatory)][string]$Python,[Parameter(Mandatory)][string]$Extractor,
      [Parameter(Mandatory)][string]$Tatqa,[string]$Run="replay",[string]$ApprovedPublicReceipts)
$ErrorActionPreference="Stop"
if($Run -notmatch '^[A-Za-z0-9_-]+$' -or (Test-Path (Join-Path $PSScriptRoot $Run))){throw "Choose a new run name"}
$research=(Resolve-Path "$PSScriptRoot\..\..").Path
$repo=(Resolve-Path "$research\..").Path
$Python=(Resolve-Path $Python).Path
$Extractor=(Resolve-Path $Extractor).Path
$Tatqa=(Resolve-Path $Tatqa).Path
if($ApprovedPublicReceipts){$ApprovedPublicReceipts=(Resolve-Path $ApprovedPublicReceipts).Path}
$env:FR_RUN=$Run
$env:POSTGRES_URL="sqlite:///:memory:"
$env:AEKOS_ENVIRONMENT="development"
$env:HF_HUB_OFFLINE="1"
$env:PYTHONDONTWRITEBYTECODE="1"
$env:ANONYMIZED_TELEMETRY="False"
$env:OMP_NUM_THREADS="2"
$env:PYTHONIOENCODING="utf-8"
$env:PYTHONPATH="$research\tests;$Extractor\tests;$repo\backend;$research;$Extractor;$env:PYTHONPATH"
function Invoke-FrStage {
    & $Python @args
    if($LASTEXITCODE){throw "Benchmark stage failed: $args"}
}
Push-Location $research
try {
    $prefix="benchmarks/final-research"
    Invoke-FrStage "$prefix/generation.py"
    Invoke-FrStage "$prefix/generation.py" --schema
    Invoke-FrStage "$prefix/temporal.py"
    Invoke-FrStage "$prefix/comparison.py" $Tatqa
    Invoke-FrStage "$prefix/maintenance.py"
    Invoke-FrStage "$prefix/scale.py"
    Invoke-FrStage "$prefix/controls.py"
    Invoke-FrStage "$prefix/supplement.py"
    Invoke-FrStage "$prefix/generation.py" --full
    Invoke-FrStage "$prefix/generation.py" --dense
    Invoke-FrStage "$prefix/serving.py"
    Invoke-FrStage "$prefix/wording_ablation.py"
    if($ApprovedPublicReceipts){Invoke-FrStage "$prefix/providers.py" $ApprovedPublicReceipts}
    $env:PYTHONPATH="$repo\backend;$env:PYTHONPATH"
    Set-Location "$repo\backend"
    Invoke-FrStage -m pytest -p no:cacheprovider -q "$PSScriptRoot\application_probe.py"
    Set-Location $research
    Invoke-FrStage "$prefix/analysis.py"
    Invoke-FrStage "$prefix/export.py"
    Invoke-FrStage "$prefix/verify.py" --capture
    $env:PYTHONPATH="$PSScriptRoot;$env:PYTHONPATH"
    Invoke-FrStage -m pytest -p no:cacheprovider -q "$prefix/test_fr.py"
} finally { Pop-Location }

