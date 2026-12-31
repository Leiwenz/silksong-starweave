param(
    [string]$GameRoot = $env:SILKSONG_GAME_ROOT,
    [string]$Dotnet = ''
)
$ErrorActionPreference='Stop'
if (!$GameRoot) {
    $localProps = Join-Path $PSScriptRoot 'HornetCrest\SilksongPath.props'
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
Push-Location $PSScriptRoot
try {
    $target=Get-Content -LiteralPath 'BuildTarget.json' -Raw -Encoding UTF8 | ConvertFrom-Json
    if ((Get-FileHash -LiteralPath "$GameRoot\Hollow Knight Silksong_Data\Managed\Assembly-CSharp.dll").Hash -ne $target.GameAssemblyHash) {
        throw 'Recheck game APIs and refresh ReferenceData first.'
    }
    if ((Get-FileHash -LiteralPath 'ReferenceData\sources.json').Hash -ne $target.ReferenceHash) {
        throw 'Review the extracted game metadata before building.'
    }
    Write-Output "Building for Silksong $($target.GameVersion), Steam build $($target.SteamBuild), Unity $($target.UnityVersion)"
    & $Dotnet run --project BuildRefs/BuildRefs.csproj "-p:GameRoot=$GameRoot" -- $GameRoot
    if ($LASTEXITCODE) {throw 'Build reference generation failed.'}
    & $Dotnet build HornetCrest/HornetCrest.csproj -c Release -p:SkipModDeploy=true "-p:GameRoot=$GameRoot" -p:NuGetAudit=false
    if ($LASTEXITCODE) {throw 'HornetCrest build failed.'}
    & $Dotnet build Source/MiyabiCompat.csproj -c Release "-p:GameRoot=$GameRoot"
    if ($LASTEXITCODE) {throw 'Miyabi build failed.'}
    $staging=Join-Path $PSScriptRoot 'stage'
    New-Item -ItemType Directory -Path $staging -Force | Out-Null
    foreach($plug in @('Customizer','CustomizerT2D','chenkehan-HornetCrest')) {
        New-Item -ItemType Directory -Path "$staging\$plug" -Force | Out-Null
    }
    foreach($plug in @('Customizer','CustomizerT2D')) {
        Copy-Item -LiteralPath "$GameRoot\BepInEx\plugins\$plug\$plug.dll" -Destination "$staging\$plug" -Force
    }
    Copy-Item -LiteralPath HornetCrest\bin\Release\netstandard2.1\HornetCrest.dll,HornetCrest\bin\Release\netstandard2.1\HornetCrest.pdb -Destination "$staging\chenkehan-HornetCrest" -Force
    Copy-Item -LiteralPath Source\bin\Release\netstandard2.1\MiyabiHornetCrestCompat.dll -Destination $staging -Force
    & "$PSScriptRoot\Verification\BuildAndCheck.ps1" -GameRoot $GameRoot -Dotnet $Dotnet -PluginRoot $staging -SkipBuild
    $files=[ordered]@{}
    foreach($name in @('chenkehan-HornetCrest/HornetCrest.dll','chenkehan-HornetCrest/HornetCrest.pdb','MiyabiHornetCrestCompat.dll')) {
        $files[$name]=(Get-FileHash -LiteralPath (Join-Path $staging $name)).Hash
    }
    $receipt=[ordered]@{Target=$target;Files=$files}
    $receipt | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath "$staging\release.json" -Encoding UTF8
    Write-Output 'Staged build, reference audit and static checks complete. No files installed.'
} finally {Pop-Location}
