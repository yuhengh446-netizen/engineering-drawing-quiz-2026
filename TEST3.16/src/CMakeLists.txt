#子目录下的源文件，取名为SRC,让父级目录可见
aux_source_directory(${CMAKE_CURRENT_SOURCE_DIR} SRC)
set(SRC ${SRC} PARENT_SCOPE)