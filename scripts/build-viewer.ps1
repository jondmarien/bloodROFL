# Builds the match viewer. It needs the UI packages of Blood, which are fetched once.
#   pwsh -File scripts/build-viewer.ps1 [-Root E:\ROFL-X-Blood-work] [-Zstd folder with zstd.lib] [-Out rofl-viewer.exe]
#
# Blood lets a package be a program or a library for a program next to it, not both. So the
# parser is staged without its programs beside the viewer, and rofl.exe is built as before.
param([string]$Root = 'E:\ROFL-X-Blood-work', [string]$Zstd, [string]$Out)
$repo = Split-Path $PSScriptRoot
# The build runs in another folder, so relative paths are resolved here.
function Resolve-Given([string]$path) { $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($path) }
$Root = Resolve-Given $Root
if ($Zstd) { $Zstd = Resolve-Given $Zstd }
if ($Out) { $Out = Resolve-Given $Out }
$work = "$Root\viewer"
if (-not $Out) { $Out = "$work\rofl-viewer.exe" }
. "$PSScriptRoot\native-env.ps1" -Root $Root -Blood | Out-Null
if ($Zstd) { $env:LIB = "$Zstd;$env:LIB" }
$env:BLOOD_DB = "$work\store"
$stage = "$work\stage"
New-Item -ItemType Directory -Force "$stage\blood", "$stage\viewer" | Out-Null
$programs = 'main.blood', 'benchmark.blood', 'bench_main.blood', 'transport_benchmark.blood', 'transport_bench_main.blood'
$wanted = @(Get-ChildItem "$repo\blood\*.blood" | Where-Object { $_.Name -notin $programs -and $_.Name -notlike '*_tests.blood' }) + @(Get-ChildItem "$repo\viewer\replay\*.blood")
Get-ChildItem "$stage\blood" | Where-Object { $_.Name -notin $wanted.Name } | Remove-Item
Copy-Item $wanted "$stage\blood"
Get-ChildItem "$stage\viewer" | Remove-Item
Copy-Item "$repo\viewer\*.blood" "$stage\viewer"
Copy-Item "$repo\viewer\package.lock" $stage
$manifest = [IO.File]::ReadAllText("$repo\blood\package.blood") -replace '(?m)^\s*entry:.*\n', ''
[IO.File]::WriteAllText("$stage\blood\package.blood", $manifest)
[IO.File]::WriteAllText("$stage\workspace.blood", "Workspace { members: [`"blood`", `"viewer`"] }`n")
Set-Location $stage
blood pkg fetch
if ($LASTEXITCODE) { exit 1 }
blood check
if ($LASTEXITCODE) { exit 1 }
blood lint viewer
blood test
if ($LASTEXITCODE) { exit 1 }
blood build viewer.main --release -o $Out
exit $LASTEXITCODE