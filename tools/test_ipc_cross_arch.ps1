param(
    [ValidateRange(1, 10000000)][int]$Count = 10000,
    [string]$VsRoot
)

$ErrorActionPreference = 'Stop'
$installer = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer'
if (-not $VsRoot) {
    $VsRoot = & (Join-Path $installer 'vswhere.exe') -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if (-not $VsRoot) { throw 'Supply -VsRoot with the Visual Studio Build Tools installation directory.' }
}

function Invoke-IpcPair([string]$Writer, [string]$Reader) {
    $name = "Local\TachyonVR_Test_$([guid]::NewGuid().ToString('N'))"
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $Writer
    $start.Arguments = "--writer $name --count $Count"
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $process = [System.Diagnostics.Process]::Start($start)
    try {
        & $Reader --reader $name --count $Count
        if ($LASTEXITCODE -ne 0) {
            if ($process.HasExited) { Write-Host $process.StandardError.ReadToEnd() }
            throw 'Reader failed.'
        }
        if (-not $process.WaitForExit(5000)) { throw 'Writer did not finish.' }
        if ($process.ExitCode -ne 0) { throw "Writer failed. $($process.StandardError.ReadToEnd())" }
        Write-Host $process.StandardOutput.ReadToEnd().Trim()
    } finally {
        if (-not $process.HasExited) { $process.Kill() }
        $process.Dispose()
    }
}

$originalPath = $env:Path
$cmake = Join-Path $VsRoot 'Common7\IDE\CommonExtensions\Microsoft\CMake'
$exe = @{}
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    $env:Path = "$installer;$cmake\CMake\bin;$cmake\Ninja;$env:Path"
    foreach ($arch in 'x86', 'x64') {
        $batch = if ($arch -eq 'x86') { 'vcvarsamd64_x86.bat' } else { 'vcvars64.bat' }
        $vcvars = Join-Path $VsRoot "VC\Auxiliary\Build\$batch"
        $build = "build\ipc-$arch"
        $steps = @(
            "call `"$vcvars`"",
            "cmake --fresh -S tests -B $build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_COMPILE_WARNING_AS_ERROR=ON",
            "cmake --build $build --verbose"
        )
        & $env:ComSpec /d /c ($steps -join ' && ')
        if ($LASTEXITCODE -ne 0) { throw "$arch build failed." }
        $exe[$arch] = (Resolve-Path -LiteralPath "$build\test_ipc_loopback.exe").Path
        $output = & $exe[$arch] --self-test
        $output
        if ($LASTEXITCODE -ne 0 -or -not ($output -match "^$arch --self-test PASS")) {
            throw "$arch self-test failed or wrong architecture."
        }
    }
    Invoke-IpcPair $exe.x86 $exe.x64
    Invoke-IpcPair $exe.x64 $exe.x86
} finally {
    $env:Path = $originalPath
    Pop-Location
}
