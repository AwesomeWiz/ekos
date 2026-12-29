# Run in PowerShell. No dependency installation, no existing database connection.
param(
    [Parameter(Mandatory)][string]$Destination,
    [switch]$WithLocalModel
)
$ErrorActionPreference='Stop'
$app = (Resolve-Path "$PSScriptRoot\..\..\..\..\final-integration").Path
$root = (Resolve-Path "$app\..").Path
$cache = "$root\.pytest_cache\zep-audit"
$py = "$root\.runtime\python\cpython-3.12.14-windows-x86_64-none\python.exe"
if (Test-Path -LiteralPath $Destination) { throw 'Use a new output directory outside tracked files' }
if ((git -C "$cache\graphiti" rev-parse HEAD) -ne '946db6bd543ae45aa657bf855afd8d8a64ef1e16') { throw 'Graphiti pin' }
if ((git -C $app rev-parse HEAD) -ne 'd48e4a3028c49d52b6aedef42f987120929e05a9') { throw 'Integration pin' }
if ((git -C $PSScriptRoot rev-parse HEAD) -ne 'a2535e4e18c0c251f2651a62499ced581d8dfd81') { throw 'Research pin' }
foreach ($tree in @($app,"$cache\graphiti",$PSScriptRoot)) {
    git -C $tree diff --quiet HEAD --
    if ($LASTEXITCODE) { throw 'Tracked baseline drift' }
}
$env:PYTHONDONTWRITEBYTECODE='1'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
$env:GRAPHITI_TELEMETRY_ENABLED='false'
$env:POSTHOG_DISABLED='true'
$env:PYTHONIOENCODING='utf-8'
$env:NEO_CACHE="$HOME\.Neo4jDesktop2\Cache"
$env:GB_SCRATCH=$cache
$env:BGE_HOME="$HOME\.cache\huggingface\hub\models--BAAI--bge-base-en-v1.5\snapshots"
$env:PYTHONPATH="$cache\graphiti;$cache\client;$cache\vendor;$root\.venv\Lib\site-packages;$app\tide-research;$app\tide-research\tests;$app\backend"
function Invoke-GBReplay {
    param([string]$Program,[string[]]$Arguments)
    & $py "$PSScriptRoot\$Program.py" @Arguments
    if ($LASTEXITCODE) { throw "Failed $Program" }
}
New-Item -ItemType Directory -Path $Destination | Out-Null
Push-Location -LiteralPath $Destination
try {
    Invoke-GBReplay exchange
    foreach ($size in @(1000,10000,100000)) {
        foreach ($arm in @('tide','graph','stats')) {
            Invoke-GBReplay structured @($arm,$size,"run-$arm-$size.json")
        }
    }
    foreach ($size in @(1000,100000,10000)) {
        foreach ($arm in @('graph','stats','tide')) {
            Invoke-GBReplay structured @($arm,$size,"repeat2-$arm-$size.json")
        }
    }
    foreach ($arm in @('stats','tide','graph')) {
        Invoke-GBReplay structured @($arm,1000,"repeat3-$arm-1000.json")
    }
    foreach ($arm in @('v3','graph')) { Invoke-GBReplay metadata @($arm,32) }
    if ($WithLocalModel) {
        Invoke-GBReplay official
        Invoke-GBReplay reader
        Invoke-GBReplay official @('--direct')
    }
    Invoke-GBReplay analyze
    Invoke-GBReplay chart
} finally { Pop-Location }
