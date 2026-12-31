param([Parameter(Mandatory=$true)][string]$Sandbox,[string]$Dotnet='dotnet')
$ErrorActionPreference='Stop'
$dev=Split-Path -Parent $PSScriptRoot
$Sandbox=(Resolve-Path -LiteralPath $Sandbox).ProviderPath
$target=Get-Content -LiteralPath "$dev\BuildTarget.json" -Encoding UTF8 -Raw | ConvertFrom-Json
$plugin="$Sandbox\BepInEx\plugins"
if((Split-Path -Leaf $Sandbox) -ne 'test-game' -or !(Test-Path -LiteralPath "$Sandbox\saves\default") -or !(Test-Path -LiteralPath "$plugin\LocalTestProbe.dll")){throw 'Requires isolated test-game copy with offline probe and sandbox save directory.'}
if(Get-Process -Name "Hollow Knight Silksong" -ErrorAction SilentlyContinue){throw 'A game is already running.'}
if((Get-FileHash -LiteralPath "$Sandbox\Hollow Knight Silksong_Data\Managed\Assembly-CSharp.dll").Hash -ne $target.GameAssemblyHash){throw 'Revalidate for this game build.'}
$receipt=Get-Content -LiteralPath "$dev\stage\release.json" -Raw -Encoding UTF8 | ConvertFrom-Json
foreach($entry in $receipt.Files.PSObject.Properties){
    if($entry.Name -notin @('chenkehan-HornetCrest/HornetCrest.dll','chenkehan-HornetCrest/HornetCrest.pdb','MiyabiHornetCrestCompat.dll')){throw 'Unexpected staging file.'}
    $file="$dev\stage\$($entry.Name)"
    if((Get-FileHash -LiteralPath $file).Hash -ne $entry.Value){throw 'Run Build.ps1 again.'}
    Copy-Item -LiteralPath $file -Destination "$plugin\$($entry.Name)" -Force
}
Copy-Item -LiteralPath "$PSScriptRoot\Pad\bin\Release\netstandard2.1\SilkPad.dll" -Destination "$plugin\SilkPad.dll" -Force
$pad=Join-Path $env:LOCALAPPDATA 'SilkLab\session'
New-Item -ItemType Directory -Path $pad -Force | Out-Null
if(Test-Path -LiteralPath "$pad\control.txt"){throw 'Stale controller command. Inspect before starting.'}
Set-Content -LiteralPath "$pad\session.on" -Value 'offline-test'
$p=Start-Process -FilePath "$Sandbox\Hollow Knight Silksong.exe" -WorkingDirectory $Sandbox -ArgumentList '-screen-fullscreen 0 -screen-width 960 -screen-height 540 -popupwindow -logFile "..\test-player.log"' -WindowStyle Hidden -PassThru
Write-Host "Isolated test process $($p.Id)"
