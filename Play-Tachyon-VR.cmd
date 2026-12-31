@echo off
setlocal EnableExtensions DisableDelayedExpansion
if /i "%~1"=="--help" goto help
if /i "%~1"=="/?" goto help
for %%A in (status install verify disable enable uninstall self-test) do if /i "%~1"=="--%%A" goto installer

set "game="
if /i "%~1"=="--game" if not "%~2"=="" set "game=%~f2"
pushd "%~dp0" || exit /b 1
set "runtime="
set "bridgeDir="
for %%D in (. vr_companion) do if not defined runtime if exist "%%D\TachyonVR.exe" (
    cd /d "%%D"
    set "runtime=.\TachyonVR.exe"
    set "bridgeDir=."
)
for %%C in (release debug) do if not defined runtime if exist "build\x64-%%C\runtime_x64\TachyonVR.exe" set "runtime=build\x64-%%C\runtime_x64\TachyonVR.exe"
for %%C in (release debug) do if not defined bridgeDir if exist "build\x86-%%C\bridge_x86\ttf_vr_launch_x86.exe" set "bridgeDir=build\x86-%%C\bridge_x86"
if not defined runtime goto build
if "%~1"=="" goto headset
if /i "%~1"=="--companion-only" if "%~2"=="" goto companion
if defined game if "%~3"=="" goto headset
set "mode=flight"
if /i "%~1"=="--mock-hmd" goto preview
if /i "%~1"=="--starbase" (
    set "mode=starbase"
    goto preview
)
goto invalid

:headset
if not defined bridgeDir goto missing
if exist "%bridgeDir%\ttf_vr_bridge.dll.disabled" (
    echo Bridge disabled. Run --enable from the source checkout to restore game launch.
    goto companion
)
if not exist "%bridgeDir%\ttf_vr_bridge.dll" goto missing
if not exist "%bridgeDir%\ttf_vr_launch_x86.exe" goto missing
if defined game (
    "%bridgeDir%\ttf_vr_launch_x86.exe" --game "%game%"
) else (
    "%bridgeDir%\ttf_vr_launch_x86.exe"
)
if "%errorlevel%"=="3" (
    echo No game found. Starting the companion on its own.
    goto companion
)
if errorlevel 1 goto failed
goto companion

:missing
echo Missing x86 launcher or bridge. Run --status from the checkout. Starting the companion only.
:companion
echo Starting Tachyon VR with OpenXR. A desktop preview opens if OpenXR is unavailable.
echo Quest Link or Air Link: connect in Meta Quest Link and select Meta OpenXR.
echo Virtual Desktop: connect to the PC with VDXR or SteamVR selected.
echo SteamVR: start SteamVR and make it the active OpenXR runtime.
echo A test pattern means no live frames yet.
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
echo Play-Tachyon-VR.cmd                         Launch Tachyon and OpenXR with desktop fallback
echo Play-Tachyon-VR.cmd --game "PATH\Tachyon.exe"   Select retail or Remastered
echo Play-Tachyon-VR.cmd --companion-only        Skip game launch and window capture
echo Play-Tachyon-VR.cmd --mock-hmd [--ship NAME] [--preset NAME] [--screenshot FILE.png]
echo Play-Tachyon-VR.cmd --starbase              Hangar and laser preview
echo Ships: orion mako phoenix mace warhammer poseidon pegasus archangel cutlass battleaxe claymore
echo Presets: ultra_comfort balanced_pod immersion
echo From the source checkout: --status --install --verify --disable --enable --uninstall --self-test
echo Use one installer action with optional --game-dir "PATH" and --config Release or Debug.
exit /b 0
