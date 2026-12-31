set(runtime_libs d3d11 dxgi d3dcompiler windowscodecs ole32 winmm user32)
add_library(vr_session_lib STATIC openxr_session.cpp mock_hmd.cpp)
target_compile_definitions(vr_session_lib PRIVATE XR_USE_PLATFORM_WIN32 XR_USE_GRAPHICS_API_D3D11)
target_include_directories(vr_session_lib PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(vr_session_lib PUBLIC ttf_vr_headers ${runtime_libs})
if(TARGET openxr_loader)
    target_link_libraries(vr_session_lib PUBLIC openxr_loader)
else()
    target_link_libraries(vr_session_lib PUBLIC OpenXR::openxr_loader)
endif()

set(render_sources gltf_cockpit.cpp d3d11_renderer.cpp comfort.cpp viewport_screen.cpp)
foreach(source IN LISTS render_sources)
    if(NOT EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/${source}")
        message(STATUS "Building VR session library only until ${source} is available")
        return()
    endif()
endforeach()

add_executable(TachyonVR main.cpp audio_haptics.cpp ${render_sources}
    vr_stick_throttle.cpp vr_buttons_mfd.cpp vr_controls.cpp)
target_link_libraries(TachyonVR PRIVATE vr_session_lib cgltf::cgltf nlohmann_json::nlohmann_json ${runtime_libs})

if(BUILD_TESTING)
    add_executable(test_audio_haptics audio_haptics.cpp)
    target_compile_definitions(test_audio_haptics PRIVATE TTF_AUDIO_HAPTICS_TEST)
    target_link_libraries(test_audio_haptics PRIVATE winmm)
    add_test(NAME test_audio_haptics COMMAND test_audio_haptics)
    set_tests_properties(test_audio_haptics PROPERTIES TIMEOUT 10)

    add_test(NAME test_vr_controls_e2e COMMAND TachyonVR --mock-hmd --test-pattern
        --mode starbase --simulate-laser --control-mode vr-hands --benchmark-frames 2
        --width 320 --height 180 --cockpit cockpits/dist/orion_vr.glb)
    set_tests_properties(test_vr_controls_e2e PROPERTIES WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
        TIMEOUT 30 PASS_REGULAR_EXPRESSION "Starbase laser active at UV")
    # Decode a fresh capture to catch truncated files and invalid pixel data.
    add_test(NAME mock_hmd_smoke COMMAND powershell.exe -NoProfile -NonInteractive -Command [=[
        $ErrorActionPreference = 'Stop'
        Add-Type -AssemblyName System.Drawing
        $png = Join-Path $env:VR_TEST_DIR ('mock-' + [guid]::NewGuid() + '.png')
        try {
            & $env:VR_TEST_EXE --mock-hmd --screenshot $png --test-pattern --width 640 --height 360 --cockpit cockpits/dist/orion_vr.glb
            if ($LASTEXITCODE -ne 0) { throw "Runtime failed with $LASTEXITCODE" }
            $bitmap = [Drawing.Bitmap]::FromFile($png)
            try {
                if ($bitmap.RawFormat.Guid -ne [Drawing.Imaging.ImageFormat]::Png.Guid -or
                    $bitmap.Width -ne 640 -or $bitmap.Height -ne 360) { throw 'Invalid PNG' }
                $colors = @{}
                for ($x = 0; $x -lt 640; $x += 8) {
                    $colors[$bitmap.GetPixel($x,180).ToArgb()] = $true
                }
                if ($colors.Count -lt 4) { throw 'Blank screenshot' }
            } finally { $bitmap.Dispose() }
        } finally { if (Test-Path -LiteralPath $png) { Remove-Item -LiteralPath $png } }
    ]=])
    set_tests_properties(mock_hmd_smoke PROPERTIES WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
        TIMEOUT 90 ENVIRONMENT "VR_TEST_DIR=${PROJECT_SOURCE_DIR}/.local/wave4_orion;VR_TEST_EXE=$<TARGET_FILE:TachyonVR>")
endif()
