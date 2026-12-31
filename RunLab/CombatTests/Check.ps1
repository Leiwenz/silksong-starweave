param(
    [Parameter(Mandatory=$true)][string]$GameRoot,
    [string]$Dotnet = 'dotnet'
)
$ErrorActionPreference = 'Stop'
$GameRoot = (Resolve-Path -LiteralPath $GameRoot).Path
Push-Location $PSScriptRoot
try {
    $properties = @("-p:GameRoot=$GameRoot", '-p:NuGetAudit=false', '-p:SkipModDeploy=true')
    Copy-Item -LiteralPath ../../BuildTarget.json -Destination ./BuildTarget.json -Force
    & $Dotnet run --project Refs/CombatReferences.csproj -c Release @properties -- $GameRoot
    if ($LASTEXITCODE) { throw 'Generating local combat references failed.' }
    & $Dotnet build Compile/CombatCompile.csproj -c Release @properties
    if ($LASTEXITCODE) { throw 'Compiling with the current game failed.' }
    & $Dotnet run --project Core/CombatRulesTests.csproj -c Release @properties -- $GameRoot
    if ($LASTEXITCODE) { throw 'Combat rules or patch checks failed.' }
} finally { Pop-Location }
