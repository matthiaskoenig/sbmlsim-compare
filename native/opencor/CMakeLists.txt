# The C++ path of OpenCOR of the native benchmark of sbmlsim-compare: `sbmlsim-compare-opencor`,
# the runs of libOpenCOR of a simulation replayed with the C++ library of libOpenCOR, without
# python. It is built against the C++ library of the release of libOpenCOR the Python path runs,
# which `fetch_libopencor.sh` downloads from the release of libOpenCOR on GitHub:
#
#   native/opencor/fetch_libopencor.sh <version> <directory>
#   cmake -S native/opencor -B <build> -DCMAKE_BUILD_TYPE=Release \
#       -DLIBOPENCOR_DIR=<directory>/libOpenCOR-<version>-Linux-Intel-Shared
#   cmake --build <build>
#
# libOpenCOR compiles the code of a model itself (its LLVM, for the host CPU); the harness only
# reads the replay and calls the library, compiled for plain x86-64 without contractions into a
# fused multiply-add, as the other harnesses are.
cmake_minimum_required(VERSION 3.22)
project(sbmlsim_compare_opencor VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if (NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif ()

if (NOT LIBOPENCOR_DIR)
    message(FATAL_ERROR "Set LIBOPENCOR_DIR to the directory of the C++ library of libOpenCOR.")
endif ()
find_library(LIBOPENCOR_LIBRARY OpenCOR PATHS "${LIBOPENCOR_DIR}/lib" NO_DEFAULT_PATH REQUIRED)

add_executable(sbmlsim-compare-opencor src/main.cpp)
target_include_directories(sbmlsim-compare-opencor PRIVATE
    "${LIBOPENCOR_DIR}/include/libopencor/module" "${LIBOPENCOR_DIR}/include")
target_link_libraries(sbmlsim-compare-opencor PRIVATE "${LIBOPENCOR_LIBRARY}")
set_target_properties(sbmlsim-compare-opencor PROPERTIES BUILD_RPATH "${LIBOPENCOR_DIR}/lib")
target_compile_options(sbmlsim-compare-opencor PRIVATE -ffp-contract=off
    $<$<STREQUAL:${CMAKE_SYSTEM_PROCESSOR},x86_64>:-march=x86-64>)
