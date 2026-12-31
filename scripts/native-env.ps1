# Dot-source before using native tools. Changes only the current process.
param([string]$Root = 'E:\ROFL-X-Blood-work', [switch]$Blood)
$ErrorActionPreference = 'Stop'
$Root = [IO.Path]::GetFullPath($Root)
if ($Root -notmatch '^[EF]:\\[^\\]') { throw 'Choose a dedicated E: or F: directory' }
foreach ($name in 'tmp','target','cargo','cache','npm','bench','logs','bin','store','local','roaming','home','clang','sccache','pip','scratch','dotnet','uv','go','zig','worktrees','downloads','fixtures') {
    $dir = [IO.Directory]::CreateDirectory((Join-Path $Root $name))
    for ($p = $dir; $p; $p = $p.Parent) {
        if ($p.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Redirected path $p" }
    }
    $probe = Join-Path $dir.FullName ([guid]::NewGuid())
    [IO.File]::WriteAllText($probe,'probe')
    [IO.File]::Delete($probe)
}
$env:TEMP=$env:TMP=$env:TMPDIR="$root\tmp"
$env:CARGO_HOME="$root\cargo"
$env:CARGO_TARGET_DIR="$root\target"
$env:npm_config_cache="$root\npm"
$env:XDG_CACHE_HOME="$root\cache"
$env:PYTHONDONTWRITEBYTECODE="1"
$env:PIP_CACHE_DIR="$root\pip"
$env:CLANG_MODULE_CACHE_PATH="$root\clang"
$env:SCCACHE_DIR="$root\sccache"
$env:GIT_OPTIONAL_LOCKS="0"
$env:ORCA_CHAT_SCRATCH_DIR="$root\scratch"
$env:DOTNET_CLI_HOME="$root\dotnet"
$env:UV_CACHE_DIR="$root\uv"
$env:GOCACHE="$root\go"
$env:ZIG_GLOBAL_CACHE_DIR="$root\zig"
$env:Path="$root\bin;$env:Path"

$env:RAYON_NUM_THREADS = '1'
if ([IO.Path]::GetTempPath().TrimEnd('\') -ne "$root\tmp") { throw 'Unexpected temp path' }
# Use the preinstalled x64 build tools. Run in an x64 developer shell on other hosts.
if (Test-Path 'C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools\VC\Tools\MSVC\14.29.30133\lib\x64\msvcrt.lib') {
    $vc='C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools\VC\Tools\MSVC\14.29.30133'
    $sdk='C:\Program Files (x86)\Windows Kits\10'
    $env:LIB="$vc\lib\x64;$sdk\Lib\10.0.22621.0\ucrt\x64;$sdk\Lib\10.0.22621.0\um\x64"
    $env:INCLUDE="$vc\include;$sdk\Include\10.0.22621.0\ucrt;$sdk\Include\10.0.22621.0\um;$sdk\Include\10.0.22621.0\shared"
    $env:Path="$vc\bin\Hostx64\x64;$sdk\bin\10.0.22621.0\x64;$env:Path"
}
if ($Blood) {
    $env:LOCALAPPDATA="$root\local"
    $env:APPDATA="$root\roaming"
    $env:HOME=$env:USERPROFILE="$root\home"
    $env:Path="$root\blood-0.0.28\bin;$root\clang+llvm-22.1.8-x86_64-pc-windows-msvc\bin;$env:Path"
    $env:BLOOD_CACHE_DIR="$root\cache\blood"
    $env:BLOOD_DIR="$root\store"
    foreach ($p in @($env:LOCALAPPDATA,$env:APPDATA,$env:HOME,$env:BLOOD_CACHE_DIR,$env:BLOOD_DIR)){[void][IO.Directory]::CreateDirectory($p)}
    $env:BLOOD_DB="$root\store"
}
Write-Host "Temp $env:TEMP | Cargo $env:CARGO_TARGET_DIR | Root $Root"
