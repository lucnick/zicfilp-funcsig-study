#!/bin/bash
# build_redis.sh -- compile redis-server and the libraries it links with the reference clang.
#
# Reads:  src/redis/         (Redis 8.12.0 source)
# Writes: build/redis/make.log
#         build/redis/<path>/<tu>.ll and <tu>.o for every TU linked into redis-server
#         (src/ plus deps/hiredis, lua, hdr_histogram, fpconv, xxhash, tre, croaring)
#
# Run from the funcsig-study directory:  bash scripts/build_redis.sh
# With gcc-riscv64-linux-gnu installed the final link also succeeds, giving a real
# src/redis/src/redis-server binary. make -k keeps going even if it does not.

CLANG=~/testing/x7-collide/branch-clone/llvm-project/build/bin/clang
FLAGS="--target=riscv64-linux-gnu -menable-experimental-extensions -march=rv64gc_zicfilp1p0 -fcf-protection=branch -mcf-branch-label-scheme=func-sig -O2"
TOP=$(pwd)
OUT=$TOP/build/redis

rm -rf $OUT
mkdir -p $OUT

# 1. Start clean, so the dependencies are rebuilt with our compiler too.
make -C src/redis distclean > /dev/null 2>&1

# 2. Build redis-server (and its deps). Notes on the variables:
#    -save-temps=obj        keeps <tu>.bc (unoptimized IR) next to each <tu>.o
#    -Wno-gnu-line-marker   -save-temps compiles the preprocessed .i file; its line
#                           markers flood the log with -pedantic warnings
#    WARNINGS=              drops hiredis's -Werror: compiling the .i file loses macro
#                           context, so warnings like -Wparentheses-equality fire
#                           (WARNINGS is used only by deps/hiredis/Makefile)
#    MALLOC=libc            skips jemalloc (and its configure step)
#    OPTIMIZATION=-O2       replaces Redis's default "-O3 -flto"; LTO would make the
#                           .o files bitcode instead of RISC-V machine code
cd $TOP/src/redis/src
make -k -j4 redis-server CC="$CLANG $FLAGS -save-temps=obj -Wno-gnu-line-marker" \
    WARNINGS= MALLOC=libc OPTIMIZATION=-O2 > $OUT/make.log 2>&1
echo "make exit code: $? (0 = redis-server linked)"
grep -E ' error:' $OUT/make.log

# 3. Turn every bitcode file into text IR.
cd $TOP/src/redis
for bc in $(find src deps -name '*.bc'); do
    llvm-dis-22 $bc -o ${bc%.bc}.ll
done

# 4. Copy the .ll/.o pairs that make up redis-server into build/redis/, keeping
#    their relative paths. Left out: linenoise (redis-cli only), the standalone
#    lua/luac programs (lua.c, luac.c, print.c are not in liblua.a), xxhash (handled
#    below), and IR with no object (src/foo.bc is left over from the Makefile's
#    C11-atomics feature test).
for ll in $(find src deps -name '*.ll'); do
    case $ll in
        deps/linenoise/*|deps/xxhash/*|deps/lua/src/lua.ll|deps/lua/src/luac.ll|deps/lua/src/print.ll) continue ;;
    esac
    if [ ! -f ${ll%.ll}.o ]; then
        echo "skipped (no object): $ll"
        continue
    fi
    mkdir -p $OUT/$(dirname $ll)
    cp $ll ${ll%.ll}.o $OUT/$(dirname $ll)/
done

# 5. xxhash compiles xxhash.c twice (static and shared library) into hash-named
#    folders under deps/xxhash/cachedObjs/. Only the copy inside libxxhash.a is
#    linked into redis-server, so follow that symlink.
XXDIR=deps/xxhash/$(dirname $(readlink deps/xxhash/libxxhash.a))
mkdir -p $OUT/deps/xxhash
cp $XXDIR/xxhash.ll $XXDIR/xxhash.o $OUT/deps/xxhash/

echo -n "translation units copied: "
find $OUT -name '*.ll' | wc -l
