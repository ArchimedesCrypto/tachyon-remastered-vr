@echo off
setlocal EnableExtensions DisableDelayedExpansion
if /i "%~1"=="--help" goto help
if /i "%~1"=="/?" goto help
for %%A in (status install verify disable enable uninstall self-test) do if /i "%~1"=="--%%A" goto installer

pushd "%~dp0" || exit /b 1
set "runtime="
for %%C in (release debug) do if not defined runtime if exist "build\x64-%%C\runtime_x64\TachyonVR.exe" set "runtime=build\x64-%%C\runtime_x64\TachyonVR.exe"
if not defined runtime if exist "TachyonVR.exe" set "runtime=TachyonVR.exe"
if not defined runtime goto build
if "%~1"=="" goto headset
set "mode=flight"
if /i "%~1"=="--mock-hmd" goto preview
if /i "%~1"=="--starbase" (
    set "mode=starbase"
    goto preview
)
goto invalid

:headset
echo Starting Tachyon VR with OpenXR. A desktop preview opens if OpenXR is unavailable.
echo Quest Link or Air Link: connect in Meta Quest Link and select Meta OpenXR.
echo Virtual Desktop: connect to the PC with VDXR or SteamVR selected.
echo SteamVR: start SteamVR and make it the active OpenXR runtime.
echo For live play, launch Tachyon.exe from Steam with your x86 bridge loader.
echo This launcher starts only the companion. A test pattern means no live frames yet.
if exist "ttf_vr_bridge.dll.disabled" echo The installed bridge is disabled. Run --enable from the source checkout.
"%runtime%" --allow-fallback
goto done

:preview
set "ship=orion"
set "preset=ultra_comfort"
set "screenshot="
shift
:options
if "%~1"=="" goto show
if "%~2"=="" goto invalid
if /i "%~1"=="--ship" (
    set "ship=%~2"
) else if /i "%~1"=="--preset" (
    set "preset=%~2"
) else if /i "%~1"=="--screenshot" (
    set screenshot=--screenshot "%~2"
) else goto invalid
shift
shift
goto options

:show
set "id="
for %%S in (0:orion 1:mako 2:phoenix 3:mace 4:warhammer 5:poseidon 6:pegasus 7:archangel 8:cutlass 9:battleaxe 10:claymore) do (
    for /f "tokens=1,2 delims=:" %%I in ("%%S") do if /i "%ship%"=="%%J" set "id=%%I"
)
if not defined id goto invalid
if not exist "cockpits\dist\%ship%_vr.glb" (
    echo Missing cockpit for %ship%. Check the asset bundle with --status.
    goto failed
)
echo Desktop preview: %mode% / %ship% / %preset%. Drag to look, M switches scenes, Esc exits.
"%runtime%" --mock-hmd --test-pattern --mode %mode% --simulate-laser --ship %id% --preset "%preset%" %screenshot%
:done
set "result=%errorlevel%"
popd
exit /b %result%

:installer
if not exist "%~dp0tools\installer.py" (
    echo Run installer commands from the VR source checkout with Python 3.10 or newer.
    exit /b 1
)
python "%~dp0tools\installer.py" %*
exit /b %errorlevel%

:build
echo Missing TachyonVR.exe. Build from the repository root with
echo powershell -ExecutionPolicy Bypass -File tools\build.ps1 -Arch all -Config Release
:failed
popd
exit /b 1

:invalid
popd
call :help
exit /b 2

:help
echo Play-Tachyon-VR.cmd                         OpenXR with desktop fallback
echo Play-Tachyon-VR.cmd --mock-hmd [--ship NAME] [--preset NAME] [--screenshot FILE.png]
echo Play-Tachyon-VR.cmd --starbase              Hangar and laser preview
echo Ships: orion mako phoenix mace warhammer poseidon pegasus archangel cutlass battleaxe claymore
echo Presets: ultra_comfort balanced_pod immersion
echo From the source checkout: --status --install --verify --disable --enable --uninstall --self-test
echo Use one installer action with optional --game-dir "PATH" and --config Release or Debug.
exit /b 0
