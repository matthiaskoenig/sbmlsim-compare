# The C++ path of COPASI of the native benchmark of sbmlsim-compare: `sbmlsim-compare-copasi`,
# which replays a timed simulation of the Python path against a build of COPASI from the source
# of the wheel that path runs. It is configured against the workspace of that build
# (`native/copasi/build_copasi.sh`), which holds the source, the dependencies and the build tree:
#
#   native/copasi/build_copasi.sh -w <workspace>
#   cmake -S native/copasi -B <build> -DCMAKE_BUILD_TYPE=Release -DCOPASI_WORKSPACE=<workspace>
#   cmake --build <build>
#
# The harness links the static library of COPASI of that build (`libCOPASISE.a`) and the static
# libraries of its dependencies, so it runs the object code of the source the wheel of the
# Python path was built from. `python -m sbmlsim_compare native copasi` builds it and runs it.
cmake_minimum_required(VERSION 3.22)
project(sbmlsim_compare_copasi VERSION 0.1.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if (NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif ()

if (NOT COPASI_WORKSPACE)
    message(FATAL_ERROR "Set COPASI_WORKSPACE to the workspace of native/copasi/build_copasi.sh.")
endif ()
set(COPASI_SOURCE_DIR "${COPASI_WORKSPACE}/source/copasi_source")
set(COPASI_BUILD_DIR "${COPASI_WORKSPACE}/build")
set(COPASI_DEPENDENCY_DIR "${COPASI_WORKSPACE}/dependencies")
set(COPASI_LIBRARY "${COPASI_BUILD_DIR}/copasi/libCOPASISE.a")
if (NOT EXISTS "${COPASI_LIBRARY}")
    message(FATAL_ERROR "'${COPASI_WORKSPACE}' holds no build of COPASI: run build_copasi.sh.")
endif ()

# every static library of the dependencies the build of COPASI linked; their order does not
# matter, the linker is told to resolve them against one another (`--start-group`). CMake
# installs into `lib` on some distributions and into `lib64` on others (openSUSE, the cluster),
# so both are searched and an empty result is an error rather than a link which fails in the
# middle with undefined references to libsbml
file(GLOB COPASI_DEPENDENCY_LIBRARIES
    "${COPASI_DEPENDENCY_DIR}/lib/*.a" "${COPASI_DEPENDENCY_DIR}/lib64/*.a")
list(LENGTH COPASI_DEPENDENCY_LIBRARIES COPASI_DEPENDENCY_COUNT)
if (COPASI_DEPENDENCY_COUNT EQUAL 0)
    message(FATAL_ERROR
        "'${COPASI_DEPENDENCY_DIR}' holds no static library of the dependencies of COPASI "
        "in lib or lib64: run build_copasi.sh again.")
endif ()

add_executable(sbmlsim-compare-copasi src/main.cpp)
target_include_directories(sbmlsim-compare-copasi PRIVATE
    "${COPASI_SOURCE_DIR}"
    "${COPASI_BUILD_DIR}"
    "${COPASI_DEPENDENCY_DIR}/include")
target_link_libraries(sbmlsim-compare-copasi PRIVATE
    -Wl,--start-group "${COPASI_LIBRARY}" ${COPASI_DEPENDENCY_LIBRARIES} -Wl,--end-group)
find_package(Threads REQUIRED)
target_link_libraries(sbmlsim-compare-copasi PRIVATE Threads::Threads ${CMAKE_DL_LIBS})
