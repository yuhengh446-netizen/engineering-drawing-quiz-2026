cmake_minimum_required(VERSION 3.10.0)
project(Review_System VERSION 0.1.0 LANGUAGES C CXX)######项目名要改***********重要！！！！！！

include_directories(${CMAKE_SOURCE_DIR}/inc)
add_subdirectory(src)


add_executable(${PROJECT_NAME} main.cpp ${SRC})

include(CTest)
enable_testing()

find_package(OpenCV REQUIRED)
link_directories(${OpenCV_INCLUDE_DIRS})
target_link_libraries(${PROJECT_NAME} ${OpenCV_LIBS})

set(CPACK_PROJECT_NAME ${PROJECT_NAME})
set(CPACK_PROJECT_VERSION ${PROJECT_VERSION})
include(CPack)
