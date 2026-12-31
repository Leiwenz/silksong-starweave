param([string]$Dotnet = (Join-Path $env:USERPROFILE '.dotnet\dotnet.exe'))
$ErrorActionPreference = 'Stop'
$work = Join-Path $PSScriptRoot '.work'
New-Item -ItemType Directory -Path $work -Force | Out-Null
$settings = @{
    DOTNET_CLI_HOME = $work
    DOTNET_NOLOGO = '1'
    DOTNET_CLI_TELEMETRY_OPTOUT = '1'
    DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE = '1'
    DOTNET_GENERATE_ASPNET_CERTIFICATE = 'false'
    DOTNET_SKIP_FIRST_TIME_EXPERIENCE = '1'
    NUGET_PACKAGES = (Join-Path $work 'packages')
    NUGET_HTTP_CACHE_PATH = (Join-Path $work 'http')
    NUGET_SCRATCH = (Join-Path $work 'scratch')
    APPDATA = $work
    LOCALAPPDATA = $work
    TEMP = $work
    TMP = $work
}
$old = @{}
Push-Location -LiteralPath $PSScriptRoot
try {
    foreach ($key in $settings.Keys) {
        $old[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
        [Environment]::SetEnvironmentVariable($key, $settings[$key], 'Process')
    }
    & $Dotnet build .\Review.csproj -c Release --configfile .\NuGet.Config --disable-build-servers -p:UseSharedCompilation=false -v:q
    if ($LASTEXITCODE) { throw 'Review build failed.' }
    & $Dotnet .\bin\Release\net10.0\Review.dll
    if ($LASTEXITCODE) { throw 'Review tests failed.' }
} finally {
    foreach ($key in $old.Keys) {
        [Environment]::SetEnvironmentVariable($key, $old[$key], 'Process')
    }
    Pop-Location
}
