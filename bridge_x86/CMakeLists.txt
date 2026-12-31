add_executable(ttf_vr_launch_x86 vr_launcher.cpp)
target_link_libraries(ttf_vr_launch_x86 PRIVATE kernel32 user32 advapi32 d3d11 windowsapp)

add_library(vr_capture_lib STATIC frame_capture.cpp)
target_include_directories(vr_capture_lib PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
target_link_libraries(vr_capture_lib PUBLIC ttf_vr_headers opengl32 d3d11 dxgi gdi32 user32)

if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/state_probe.cpp" AND
   EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/dinput_inject.cpp")
    add_library(ttf_vr_bridge SHARED dllmain.cpp state_probe.cpp dinput_inject.cpp)
    target_link_libraries(ttf_vr_bridge PRIVATE vr_capture_lib dinput8 dxguid opengl32 d3d11 dxgi gdi32 user32)
endif()

if(BUILD_TESTING)
    add_executable(test_bridge_capture frame_capture.cpp)
    target_compile_definitions(test_bridge_capture PRIVATE TTF_CAPTURE_SMOKE_TEST)
    target_link_libraries(test_bridge_capture PRIVATE vr_capture_lib)
    add_test(NAME test_bridge_capture COMMAND test_bridge_capture)
    if(TARGET ttf_vr_bridge)
        add_test(NAME test_bridge_swap COMMAND test_bridge_capture "$<TARGET_FILE:ttf_vr_bridge>")
        # The cooperative GL host takes its bridge path as argv[1].
        add_test(NAME test_bridge_launcher COMMAND ttf_vr_launch_x86
            --game "$<TARGET_FILE:test_bridge_capture>" --bridge "$<TARGET_FILE:ttf_vr_bridge>"
            --wait-exit -- "$<TARGET_FILE:ttf_vr_bridge>")
        set_tests_properties(test_bridge_swap test_bridge_launcher PROPERTIES
            SKIP_RETURN_CODE 77 RESOURCE_LOCK bridge_ipc TIMEOUT 30)
    endif()
endif()
