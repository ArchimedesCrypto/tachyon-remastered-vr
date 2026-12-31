#requires -Version 5.1
param([ValidateSet('Release', 'Debug', 'Both')][string]$Config = 'Both')

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

function Test-OrionCapture([string]$Path, [string]$Scene) {
    $bitmap = [Drawing.Bitmap]::FromFile($Path)
    try {
        if ($bitmap.Width -ne 1280 -or $bitmap.Height -ne 720 -or
            $bitmap.RawFormat.Guid -ne [Drawing.Imaging.ImageFormat]::Png.Guid) {
            throw "Invalid 1280x720 PNG: $Path"
        }
        $colors = @{}
        for ($y = 8; $y -lt 720; $y += 24) {
            for ($x = 8; $x -lt 1280; $x += 24) {
                $colors[$bitmap.GetPixel($x,$y).ToArgb()] = $true
            }
        }
        if ($colors.Count -lt 100) { throw "Blank or incomplete render: $Path" }
        if ($Scene -eq 'starbase_laser') {
            # Sample the projected diagonal between the simulated hand and cursor (ACES Filmic output).
            $hits = 0
            for ($x = 670; $x -lt 800; $x += 5) {
                $y = [int][math]::Round(331 + ($x - 598) * 0.66)
                for ($dy = -8; $dy -le 8; ++$dy) {
                    $p = $bitmap.GetPixel($x, ($y + $dy))
                    if ($p.G -gt 110 -and $p.B -gt 120) { ++$hits; break }
                }
            }
            if ($hits -lt 18) { throw "Starbase laser missing: $Path ($hits/26 hits)" }
        }
        if ($Scene -eq 'live') {
            # Sample upper red half and lower blue half in the open Orion canopy (ACES Filmic compresses 1.0 to ~224-232).
            $top = $bitmap.GetPixel(640,250)
            $bottom = $bitmap.GetPixel(200,540)
            if ($top.R -lt 210 -or $top.B -gt 25 -or $bottom.B -lt 205 -or $bottom.R -gt 25) {
                throw "Wrong bridge pixels or orientation: $top / $bottom"
            }
        }
        Write-Host "PNG PASS $Path ($($colors.Count) sampled colors)"
    } finally { $bitmap.Dispose() }
}

function Invoke-OrionCapture([string]$Scene, [string]$Mode, [string]$Preset, [int]$Pitch) {
    $path = Join-Path $captures "orion_$Scene.png"
    $extra = @()
    if ($Mode -eq 'starbase') { $extra += '--simulate-laser' }
    & $exe @common --test-pattern --mode $Mode --preset $Preset --yaw 0 --pitch $Pitch @extra --screenshot $path
    if ($LASTEXITCODE -ne 0) { throw "Capture failed: $Scene" }
    Test-OrionCapture $path $Scene
}

function Invoke-LiveBenchmark {
    # Compile the x86-only branch against this build's bridge import library.
    $installer = Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'Microsoft Visual Studio\Installer\vswhere.exe'
    $vs = & $installer -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    if (-not $vs) { throw 'Visual Studio x86 C++ tools required.' }
    $vcvars = Join-Path $vs 'VC\Auxiliary\Build\vcvarsamd64_x86.bat'
    $dir = "build\x86-$flavor\bridge_x86"
    $compile = "cl /nologo /std:c++20 /EHsc /W4 /O2 /DTTF_WAVE4_PRODUCER /DNOMINMAX /DWIN32_LEAN_AND_MEAN /Iinclude /Fo$dir\wave4_producer.obj /Fe$dir\wave4_producer.exe runtime_x64\main.cpp $dir\ttf_vr_bridge.lib user32.lib gdi32.lib opengl32.lib"
    $originalPath = $env:Path
    try {
        $env:Path = "$(Split-Path -Parent $installer);$originalPath"
        & $env:ComSpec /d /c "call ""$vcvars"" && $compile"
        if ($LASTEXITCODE -ne 0) { throw 'Could not build x86 GL producer.' }
    } finally { $env:Path = $originalPath }

    $name = "Local\Orion_$([guid]::NewGuid().ToString('N'))"
    $ready = [Threading.EventWaitHandle]::new($false, 'ManualReset', $name)
    $producer = $null
    $proof = Join-Path $out 'bridge_readback.png'
    try {
        $producer = Start-Process -FilePath "$dir\wave4_producer.exe" -ArgumentList $name -WindowStyle Hidden -PassThru
        for ($i = 0; $i -lt 100 -and -not $ready.WaitOne(100); ++$i) {
            if ($producer.HasExited) { throw "Producer startup failed ($($producer.ExitCode)). Close any live game bridge." }
        }
        if (-not $ready.WaitOne(0)) { throw 'Timed out waiting for x86 capture.' }
        $lines = & $exe @common --mode flight --benchmark-frames 120 --screenshot $proof
        $exitCode = $LASTEXITCODE
        $lines | Set-Content -LiteralPath (Join-Path $out "latency_$flavor.log") -Encoding UTF8
        $lines | Where-Object { $_ -notmatch '^\d+,' } | ForEach-Object { Write-Host $_ }
        if ($exitCode -ne 0 -or -not ($lines -match "^Bridge PID $($producer.Id) DXGI 1280x720 capture=[13]$") -or
            -not ($lines -match '^Benchmark frames=120 live_texture_frames=120$') -or
            @($lines -match '^\d+,').Count -ne 120) {
            throw 'Benchmark failed to receive 120 live bridge frames.'
        }
        if (-not $producer.WaitForExit(5000) -or $producer.ExitCode -ne 0) {
            throw 'x86 producer did not receive active flight input and final release.'
        }
        Test-OrionCapture $proof 'live'
        Write-Host 'x86 OpenGL -> DXGI -> x64 render and return IPC PASS'
    } finally {
        if ($producer) {
            if (-not $producer.HasExited) { $producer.Kill(); $producer.WaitForExit() }
            $producer.Dispose()
        }
        $ready.Dispose()
    }
}

Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    $builds = if ($Config -eq 'Both') { 'Release', 'Debug' } else { $Config }
    foreach ($build in $builds) {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/build.ps1 -Arch all -Config $build -Test
        if ($LASTEXITCODE -ne 0) { throw "$build build or CTest failed." }
    }
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/test_ipc_cross_arch.ps1 -Count 50000
    if ($LASTEXITCODE -ne 0) { throw 'Cross-architecture IPC failed.' }

    $flavor = if ($Config -eq 'Debug') { 'debug' } else { 'release' }
    $exe = "build\x64-$flavor\runtime_x64\TachyonVR.exe"
    $glb = 'cockpits/dist/orion_vr.glb'
    $common = @('--mock-hmd','--cockpit',$glb,'--width','1280','--height','720')
    $out = Join-Path $PWD '.local\wave4_orion'
    $captures = Join-Path $out 'mock_hmd'
    New-Item -ItemType Directory -Force -Path $captures | Out-Null
    Invoke-OrionCapture flight_forward flight ultra_comfort 0
    Invoke-OrionCapture flight_controls flight ultra_comfort -34
    Invoke-OrionCapture flight_balanced flight balanced_pod 0
    Invoke-OrionCapture starbase_laser starbase ultra_comfort 0
    Invoke-LiveBenchmark
    & python.exe -B cockpits/schema/cockpit_schema.py $glb
    if ($LASTEXITCODE -ne 0) { throw 'Orion schema validation failed.' }
    Write-Host "Wave 4 PASS. Proof files in $out"
} finally { Pop-Location }
