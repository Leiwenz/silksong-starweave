param(
    [string]$GameRoot = $env:SILKSONG_GAME_ROOT,
    [string]$Dotnet = '',
    [string]$PluginRoot = '',
    [switch]$SkipBuild
)
$ErrorActionPreference = 'Stop'
$archiveRoot = Split-Path -Parent $PSScriptRoot
if (!$GameRoot) {
    $localProps = Join-Path $archiveRoot 'HornetCrest\SilksongPath.props'
    if (Test-Path -LiteralPath $localProps -PathType Leaf) {
        $GameRoot = ([xml](Get-Content -LiteralPath $localProps -Raw -Encoding UTF8)).Project.PropertyGroup.SilksongFolder
    }
}
if (!$GameRoot) { throw 'Pass -GameRoot or set SILKSONG_GAME_ROOT to the game installation directory.' }
$GameRoot = (Resolve-Path -LiteralPath $GameRoot).Path
if (!$Dotnet) {
    $localSdk = Join-Path $HOME '.dotnet\dotnet.exe'
    $Dotnet = if (Test-Path -LiteralPath $localSdk -PathType Leaf) { $localSdk } else { 'dotnet' }
}
# Treat both DLLs as a pair. By default inspect the actual installation.
if (!$PluginRoot) { $PluginRoot = Join-Path $GameRoot 'BepInEx\plugins' }
$PluginRoot = (Resolve-Path -LiteralPath $PluginRoot).Path
Push-Location $archiveRoot
try {
    if (!$SkipBuild) {
        & $Dotnet restore Source/MiyabiCompat.csproj --configfile Source/NuGet.Config "-p:GameRoot=$GameRoot"
        if ($LASTEXITCODE) { throw 'Compatibility project restore failed.' }
        & $Dotnet build Source/MiyabiCompat.csproj -c Release --no-restore "-p:GameRoot=$GameRoot"
        if ($LASTEXITCODE) { throw 'Compatibility project build failed.' }
        $candidate = 'Source/bin/Release/netstandard2.1/MiyabiHornetCrestCompat.dll'
        $checked = Join-Path $PluginRoot 'MiyabiHornetCrestCompat.dll'
        if ((Get-FileHash -LiteralPath $candidate).Hash -ne (Get-FileHash -LiteralPath $checked).Hash) {
            throw "The checked Miyabi plugin differs from the fresh build. Checked directory: $PluginRoot"
        }
    }
    Write-Output "Checking plugin directory: $PluginRoot"
    & $Dotnet run --project Audit/Audit.csproj "-p:GameRoot=$GameRoot" -- $GameRoot $PluginRoot
    if ($LASTEXITCODE) { throw 'Plugin reference audit failed.' }
    & $Dotnet restore Verification/Verify.csproj --configfile Source/NuGet.Config "-p:GameRoot=$GameRoot"
    if ($LASTEXITCODE) { throw 'Verification project restore failed.' }
    & $Dotnet run --project Verification/Verify.csproj --no-restore "-p:GameRoot=$GameRoot" -- $GameRoot $PluginRoot
    if ($LASTEXITCODE) { throw 'Static checks failed.' }
    Write-Output 'Checks completed. No game files were installed or changed.'
} finally { Pop-Location }
