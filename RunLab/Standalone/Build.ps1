param(
    [string]$GameRoot = $env:SILKSONG_GAME_ROOT,
    [string]$Dotnet = ''
)
$ErrorActionPreference = 'Stop'
if (!$GameRoot) { throw 'Pass -GameRoot or set SILKSONG_GAME_ROOT to the Silksong installation directory.' }
$GameRoot = (Resolve-Path -LiteralPath $GameRoot).Path
if (!$Dotnet) {
    $localSdk = Join-Path $HOME '.dotnet\dotnet.exe'
    $Dotnet = if (Test-Path -LiteralPath $localSdk -PathType Leaf) { $localSdk } else { 'dotnet' }
}
if (Test-Path -LiteralPath $Dotnet -PathType Leaf) { $Dotnet = (Resolve-Path -LiteralPath $Dotnet).Path }
$work = Join-Path $PSScriptRoot '.work'
$dist = Join-Path $PSScriptRoot 'dist'
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$targetFile = Join-Path $repo 'BuildTarget.json'
$target = Get-Content -LiteralPath $targetFile -Raw -Encoding UTF8 | ConvertFrom-Json
$gameAssembly = Join-Path $GameRoot 'Hollow Knight Silksong_Data\Managed\Assembly-CSharp.dll'
if ((Get-FileHash -LiteralPath $gameAssembly).Hash -ne $target.GameAssemblyHash) {
    throw "Expected Silksong $($target.GameVersion), Steam build $($target.SteamBuild). Recheck APIs before upgrading."
}
foreach ($file in 'BepInEx.dll','0Harmony.dll','Mono.Cecil.dll') {
    if (!(Test-Path -LiteralPath (Join-Path $GameRoot "BepInEx\core\$file") -PathType Leaf)) {
        throw "Missing BepInEx 5 core file: $file"
    }
}
New-Item -ItemType Directory -Path $work -Force | Out-Null
Copy-Item -LiteralPath $targetFile -Destination (Join-Path $work 'BuildTarget.json') -Force
$nuget = Join-Path $work 'NuGet.Config'
'<configuration><packageSources><clear /></packageSources></configuration>' | Set-Content -LiteralPath $nuget -Encoding ASCII

function Invoke-StarWeaveBuild {
    param([string]$Name)
    $project = if ($Name -eq 'StarWeave') { 'StarWeave.csproj' } else { 'BuildTools.csproj' }
    $project = Join-Path $PSScriptRoot $project
    $output = Join-Path $work $Name
    $artifacts = Join-Path $work "artifacts\$Name"
    $settings = @("-p:GameRoot=$GameRoot", "-p:Tool=$Name", "-p:RestoreConfigFile=$nuget", '-p:NuGetAudit=false')
    & $Dotnet build $project -c Release --artifacts-path $artifacts -o $output --nologo @settings
    if ($LASTEXITCODE) { throw "Failed to build $Name." }
}

Push-Location $work
try {
    # BuildRefs and Audit are linked as source. Their outputs stay here.
    Invoke-StarWeaveBuild 'BuildRefs'
    & $Dotnet '.\BuildRefs\StarWeave.BuildRefs.dll' $GameRoot
    if ($LASTEXITCODE) { throw 'Reference generation failed.' }
    Invoke-StarWeaveBuild 'StarWeave'
    $output = Join-Path $work 'StarWeave'
    $dll = Join-Path $output 'StarWeave.dll'
    Invoke-StarWeaveBuild 'Audit'
    & $Dotnet '.\Audit\StarWeave.Audit.dll' $GameRoot $output
    if ($LASTEXITCODE) { throw 'Runtime references do not match the installed game.' }
    Invoke-StarWeaveBuild 'Verify'
    & $Dotnet '.\Verify\StarWeave.Verify.dll' $dll $targetFile $GameRoot
    if ($LASTEXITCODE) { throw 'Standalone verification failed.' }

    $readme = Join-Path $PSScriptRoot 'README.md'
    $version = [Reflection.AssemblyName]::GetAssemblyName($dll).Version.ToString(3)
    $zipName = "StarWeave-$version.zip"
    $zipPath = Join-Path $work $zipName
    $pluginPath = 'BepInEx/plugins/StarWeave/StarWeave.dll'
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $stream = [IO.File]::Create($zipPath)
    try {
        $zip = [IO.Compression.ZipArchive]::new($stream, [IO.Compression.ZipArchiveMode]::Create, $true)
        try {
            [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $dll, $pluginPath) | Out-Null
            [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $readme, 'README.md') | Out-Null
        } finally { $zip.Dispose() }
    } finally { $stream.Dispose() }
    $zip = [IO.Compression.ZipFile]::OpenRead($zipPath)
    try {
        if ($zip.Entries.Count -ne 2 -or !$zip.GetEntry($pluginPath) -or !$zip.GetEntry('README.md')) {
            throw 'Unexpected contents in standalone package.'
        }
        $binary = $zip.GetEntry($pluginPath).Open()
        try { $hash = (Get-FileHash -InputStream $binary -Algorithm SHA256).Hash }
        finally { $binary.Dispose() }
        if ($hash -ne (Get-FileHash -LiteralPath $dll).Hash) { throw 'Package binary hash mismatch.' }
    } finally { $zip.Dispose() }
    New-Item -ItemType Directory -Path $dist -Force | Out-Null
    Copy-Item -LiteralPath $dll,$zipPath -Destination $dist -Force
    Write-Output "Standalone $version for $($target.GameVersion), SHA256 $hash"
    Write-Output "Package: $dist\$zipName. No files installed."
} finally { Pop-Location }
