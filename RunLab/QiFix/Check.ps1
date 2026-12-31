param(
    [Parameter(Mandatory=$true)][string]$GameRoot,
    [string]$Dotnet = 'dotnet'
)
$ErrorActionPreference = 'Stop'
$GameRoot = (Resolve-Path -LiteralPath $GameRoot).Path
Push-Location $PSScriptRoot
try {
    $options = @("-p:GameRoot=$GameRoot",'-p:SkipModDeploy=true','-p:UseSharedCompilation=false','-p:NuGetAudit=false')
    & $Dotnet build Compile/Compile.csproj -c Release @options
    if ($LASTEXITCODE) { throw 'Candidate compile failed.' }
    & $Dotnet run --project Tests/Tests.csproj -c Release @options -- '../../records/bay/reef-counter-aa-switches.json' $GameRoot 'Compile/bin/Release/netstandard2.1/HornetCrest.dll'
    if ($LASTEXITCODE) { throw 'Candidate offline verification failed.' }
} finally { Pop-Location }
