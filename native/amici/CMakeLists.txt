# The C++ path of AMICI of the native benchmark of sbmlsim-compare: `sbmlsim-compare-amici`, the
# generated C++ of one model with the C++ runtime of AMICI, without python. It is configured per
# model by `python -m sbmlsim_compare native amici`, against the model AMICI compiled for the
# Python path (its directory in the cache of sbmlsim-compare) and the installed package of AMICI:
#
#   cmake -S native/amici -B <build> -DCMAKE_BUILD_TYPE=Release \
#       -DAMICI_MODEL_DIR=<the directory of the compiled model> -DAmici_DIR=<amici>/_installation/lib/cmake/Amici
#   cmake --build <build>
#
# The harness links the static library of the model which the extension of the Python path links
# (`<model>/build_model_ext/lib<model>.a`) and the `libamici.a` of the installed package, so both
# paths run the same object code of the model and of AMICI.
cmake_minimum_required(VERSION 3.22)
project(sbmlsim_compare_amici VERSION 0.2.0 LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if (NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif ()

if (NOT AMICI_MODEL_DIR)
    message(FATAL_ERROR "Set AMICI_MODEL_DIR to the directory of a model AMICI compiled.")
endif ()
find_package(Amici REQUIRED CONFIG)

# the model: the static library the build of its extension wrote (`build_model_ext/lib<name>.a`),
# which the extension links, with the headers of the generated code of its directory; its export
# names the directory AMICI compiled it in before it moved the model into the cache, so the
# library is imported here
file(GLOB MODEL_LIBRARY "${AMICI_MODEL_DIR}/build_model_ext/lib*.a")
list(LENGTH MODEL_LIBRARY found)
if (NOT found EQUAL 1)
    message(FATAL_ERROR "${AMICI_MODEL_DIR}/build_model_ext has no static library of the model.")
endif ()
add_library(model STATIC IMPORTED)
set_target_properties(model PROPERTIES
    IMPORTED_LOCATION "${MODEL_LIBRARY}"
    INTERFACE_INCLUDE_DIRECTORIES "${AMICI_MODEL_DIR}"
    INTERFACE_LINK_LIBRARIES Upstream::amici)
set_target_properties(Upstream::amici PROPERTIES
    MAP_IMPORTED_CONFIG_RELEASE Release
    MAP_IMPORTED_CONFIG_RELWITHDEBINFO "RelWithDebInfo;Release")

add_executable(sbmlsim-compare-amici src/main.cpp)
target_link_libraries(sbmlsim-compare-amici PRIVATE model)
# the flags AMICI and its models are compiled with (`model_amici.COMPILE_FLAGS`): no contraction
# into a fused multiply-add, so the harness computes what the Python path computes
target_compile_options(sbmlsim-compare-amici PRIVATE -ffp-contract=off)
target_compile_definitions(sbmlsim-compare-amici PRIVATE HARNESS_VERSION="${PROJECT_VERSION}")
