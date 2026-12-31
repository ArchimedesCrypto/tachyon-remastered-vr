param(
    [ValidateSet('x64', 'x86', 'all')][string]$Arch = 'all',
    [ValidateSet('Debug', 'Release')][string]$Config = 'Release',
    [switch]$Test,
    [switch]$Clean
)

$ErrorActionPreference = 'Stop'
$vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
if (-not (Test-Path -LiteralPath $vswhere)) {
    throw 'Install Visual Studio Build Tools with the C++ desktop workload.'
}
$vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if ($LASTEXITCODE -ne 0 -or -not $vs) {
    throw 'vswhere could not find the Visual Studio x86/x64 C++ tools.'
}

$cmakeRoot = Join-Path $vs 'Common7\IDE\CommonExtensions\Microsoft\CMake'
$originalPath = $env:Path
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    # Some Visual Studio setup scripts also invoke vswhere by name.
    $env:Path = "$(Split-Path -Parent $vswhere);$env:Path"
    if (-not (Get-Command cmake.exe -ErrorAction SilentlyContinue) -or
        -not (Get-Command ctest.exe -ErrorAction SilentlyContinue)) {
        $env:Path = "$cmakeRoot\CMake\bin;$env:Path"
    }
    if (-not (Get-Command ninja.exe -ErrorAction SilentlyContinue)) {
        $env:Path = "$cmakeRoot\Ninja;$env:Path"
    }

    $targets = if ($Arch -eq 'all') { 'x64', 'x86' } else { $Arch }
    foreach ($target in $targets) {
        $preset = "$target-$Config".ToLowerInvariant()
        $batch = if ($target -eq 'x64') { 'vcvars64.bat' } else { 'vcvarsamd64_x86.bat' }
        $vcvars = Join-Path $vs "VC\Auxiliary\Build\$batch"
        Write-Host "== $preset =="

        # Keep each vcvars environment in its own process, including the build and tests.
        $configure = "cmake --preset $preset"
        $build = "cmake --build --preset $preset"
        if ($Clean) {
            $configure += ' --fresh'
            $build += ' --clean-first'
        }
        $steps = @("call `"$vcvars`"", $configure, $build)
        if ($Test) { $steps += "ctest --preset $preset --output-on-failure" }
        & $env:ComSpec /d /c ($steps -join ' && ')
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
}
finally {
    $env:Path = $originalPath
    Pop-Location
}
