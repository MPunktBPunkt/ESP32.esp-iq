cmake_minimum_required(VERSION 3.16)
set(PROJECT_VER "0.1.0-phase9")
set(EXTRA_COMPONENT_DIRS
    "${CMAKE_CURRENT_LIST_DIR}/../../../technology-audit/audits/esp32-s3-tx-phy-2026-11/desk/esp32-iq-tx/firmware")
set(COMPONENTS main)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(nco_iq_tx)
