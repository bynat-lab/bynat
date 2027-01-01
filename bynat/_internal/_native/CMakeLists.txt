cmake_minimum_required(VERSION 3.25)

cmake_policy(SET CMP0091 NEW)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

project(bynat_native LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(Python 3.11 REQUIRED COMPONENTS Interpreter Development.Module)

execute_process(
    COMMAND "${Python_EXECUTABLE}" -m nanobind --cmake_dir
    OUTPUT_STRIP_TRAILING_WHITESPACE
    OUTPUT_VARIABLE nanobind_ROOT
    RESULT_VARIABLE nanobind_result
)
if(NOT nanobind_result EQUAL 0)
    message(FATAL_ERROR "Failed to locate nanobind cmake directory")
endif()

find_package(nanobind CONFIG REQUIRED)

nanobind_add_module(_native_ext NB_STATIC module.cpp)

if(MSVC)
    target_compile_options(_native_ext PRIVATE $<$<NOT:$<CONFIG:Debug>>:/O2> /EHsc)
else()
    target_compile_options(_native_ext PRIVATE -O3)
endif()

install(TARGETS _native_ext LIBRARY DESTINATION bynat/_internal)
