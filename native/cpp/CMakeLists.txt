# The C++ path of the native benchmark of sbmlsim-compare: `sbmlsim-compare-cpp` on the C++ API
# of libroadrunner. Configure it against an install of `build_roadrunner.sh`:
#
#   cmake -S native/cpp -B native/cpp/build -DCMAKE_BUILD_TYPE=Release \
#       -DROADRUNNER_INSTALL_PREFIX=<workspace>/install -DLLVM_INSTALL_PREFIX=<workspace>/llvm
#   cmake --build native/cpp/build
cmake_minimum_required(VERSION 3.20)
project(sbmlsim_compare_cpp VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if (NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif ()

if (NOT ROADRUNNER_INSTALL_PREFIX)
    message(FATAL_ERROR "Set ROADRUNNER_INSTALL_PREFIX to the install of build_roadrunner.sh.")
endif ()
list(APPEND CMAKE_PREFIX_PATH "${ROADRUNNER_INSTALL_PREFIX}")
find_package(roadrunner CONFIG REQUIRED)

# the reader and the writer of the JSON of the tasks and the measurements, a release pinned by
# its sha256
include(FetchContent)
FetchContent_Declare(
    json
    URL https://github.com/nlohmann/json/releases/download/v3.12.0/json.tar.xz
    URL_HASH SHA256=42f6e95cad6ec532fd372391373363b62a14af6d771056dbfc86160e6dfff7aa
    DOWNLOAD_EXTRACT_TIMESTAMP TRUE
)
FetchContent_MakeAvailable(json)

# where libroadrunner and this harness were built from, which every measurement records: the
# commit and the requested revision `build_roadrunner.sh` writes next to the install, and the
# commit of sbmlsim-compare and whether its checkout had changes when it was configured
file(STRINGS "${ROADRUNNER_INSTALL_PREFIX}/COMMIT" ROADRUNNER_COMMIT LIMIT_COUNT 1)
set(ROADRUNNER_REVISION "${ROADRUNNER_COMMIT}")
if (EXISTS "${ROADRUNNER_INSTALL_PREFIX}/REVISION")
    file(STRINGS "${ROADRUNNER_INSTALL_PREFIX}/REVISION" ROADRUNNER_REVISION LIMIT_COUNT 1)
endif ()
# the flags libroadrunner was compiled with, which the harness is compiled with as well: no
# contraction into a fused multiply-add and the baseline of x86-64 (see build_roadrunner.sh), so
# the C++ path computes what the wheel of the Python path computes on every machine
if (NOT EXISTS "${ROADRUNNER_INSTALL_PREFIX}/FLAGS")
    message(FATAL_ERROR "${ROADRUNNER_INSTALL_PREFIX} records no flags (FLAGS); build it again "
        "with build_roadrunner.sh, whose flags make the C++ path the Python path bitwise.")
endif ()
file(STRINGS "${ROADRUNNER_INSTALL_PREFIX}/FLAGS" ROADRUNNER_FLAGS LIMIT_COUNT 1)
separate_arguments(ROADRUNNER_FLAGS UNIX_COMMAND "${ROADRUNNER_FLAGS}")

find_package(Git QUIET)
set(SBMLSIM_COMPARE_COMMIT "")
set(SBMLSIM_COMPARE_DIRTY "false")
if (GIT_FOUND)
    execute_process(
        COMMAND "${GIT_EXECUTABLE}" rev-parse HEAD
        WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
        OUTPUT_VARIABLE SBMLSIM_COMPARE_COMMIT OUTPUT_STRIP_TRAILING_WHITESPACE
        ERROR_QUIET)
    execute_process(
        COMMAND "${GIT_EXECUTABLE}" status --porcelain --untracked-files=no
        WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
        OUTPUT_VARIABLE changes OUTPUT_STRIP_TRAILING_WHITESPACE
        ERROR_QUIET)
    if (changes)
        set(SBMLSIM_COMPARE_DIRTY "true")
    endif ()
endif ()

add_executable(sbmlsim-compare-cpp src/main.cpp)
target_link_libraries(sbmlsim-compare-cpp PRIVATE roadrunner::roadrunner nlohmann_json::nlohmann_json)
target_compile_options(sbmlsim-compare-cpp PRIVATE ${ROADRUNNER_FLAGS})
target_compile_definitions(sbmlsim-compare-cpp PRIVATE
    HARNESS_VERSION="${PROJECT_VERSION}"
    ROADRUNNER_COMMIT="${ROADRUNNER_COMMIT}"
    ROADRUNNER_REVISION="${ROADRUNNER_REVISION}"
    SBMLSIM_COMPARE_COMMIT="${SBMLSIM_COMPARE_COMMIT}"
    SBMLSIM_COMPARE_DIRTY=${SBMLSIM_COMPARE_DIRTY})
# the shared library is found next to the install it was linked against
set_target_properties(sbmlsim-compare-cpp PROPERTIES
    BUILD_RPATH "${ROADRUNNER_INSTALL_PREFIX}/lib")
