#!/bin/bash
# build_leveldb.sh -- compile the LevelDB library (C++) with the reference clang.
#
# Reads:  src/leveldb/       (LevelDB 1.23, git tag 1.23)
# Writes: build/leveldb-cmake/   native CMake run, only to generate port/port_config.h
#         build/leveldb/<dir>/<file>.ll and .o for each of the 38 library sources
#
# Run from the funcsig-study directory:  bash scripts/build_leveldb.sh
set -e

CLANGXX=~/testing/x7-collide/branch-clone/llvm-project/build/bin/clang++
FLAGS="--target=riscv64-linux-gnu -menable-experimental-extensions -march=rv64gc_zicfilp1p0 -fcf-protection=branch -mcf-branch-label-scheme=func-sig -O2"
SRC=src/leveldb
OUT=build/leveldb

# 1. Native CMake run (host clang-22) just to generate port_config.h. The host and
#    riscv64-linux-gnu are both LP64 Linux/glibc, and the result (fdatasync and
#    O_CLOEXEC yes; F_FULLFSYNC, crc32c, snappy no) holds for both.
cmake -S $SRC -B build/leveldb-cmake -DCMAKE_C_COMPILER=clang-22 -DCMAKE_CXX_COMPILER=clang++-22 \
    -DLEVELDB_BUILD_TESTS=OFF -DLEVELDB_BUILD_BENCHMARKS=OFF -DLEVELDB_INSTALL=OFF > build/leveldb-cmake.log

# 2. The flags CMake gives the leveldb library target (CMakeLists.txt): C++11, no
#    exceptions, no RTTI, POSIX platform. -DNDEBUG as in a release build.
LEVELDB_FLAGS="-std=c++11 -fno-exceptions -fno-rtti -DNDEBUG -DLEVELDB_PLATFORM_POSIX=1 -DLEVELDB_COMPILE_LIBRARY -I$SRC -I$SRC/include -Ibuild/leveldb-cmake/include"

# 3. The library sources, as listed for the leveldb target in CMakeLists.txt
#    (POSIX build, so env_posix.cc and not env_windows.cc).
SOURCES="db/builder.cc db/c.cc db/db_impl.cc db/db_iter.cc db/dbformat.cc db/dumpfile.cc
db/filename.cc db/log_reader.cc db/log_writer.cc db/memtable.cc db/repair.cc
db/table_cache.cc db/version_edit.cc db/version_set.cc db/write_batch.cc
table/block_builder.cc table/block.cc table/filter_block.cc table/format.cc
table/iterator.cc table/merger.cc table/table_builder.cc table/table.cc
table/two_level_iterator.cc
util/arena.cc util/bloom.cc util/cache.cc util/coding.cc util/comparator.cc
util/crc32c.cc util/env.cc util/filter_policy.cc util/hash.cc util/logging.cc
util/options.cc util/status.cc util/env_posix.cc
helpers/memenv/memenv.cc"

# 4. Two compiles per source, as for SQLite: optimized IR (-S -emit-llvm) and the
#    object (-c). Both run the same -O2 pipeline, so their functions match.
rm -rf $OUT
for f in $SOURCES; do
    mkdir -p $OUT/$(dirname $f)
    $CLANGXX $FLAGS $LEVELDB_FLAGS -S -emit-llvm $SRC/$f -o $OUT/${f%.cc}.ll
    $CLANGXX $FLAGS $LEVELDB_FLAGS -c $SRC/$f -o $OUT/${f%.cc}.o
done

echo -n "translation units built: "
find $OUT -name '*.o' | wc -l
