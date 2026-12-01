#!/bin/bash
# build_beebs.sh -- compile the BEEBS benchmarks with the reference clang.
#
# Reads:  src/beebs/         (github.com/mageec/beebs, commit 049ded9 = beebs-2.1-release + 99)
# Writes: build/beebs-make/  BEEBS's own out-of-tree build: configure.log, make.log, objects,
#                            and one linked riscv64 executable per benchmark
#         build/beebs/<benchmark>/<tu>.ll and .o   one folder per benchmark program:
#                            its own sources plus support/ (main.c, board.c, chip.c)
#
# Run from the funcsig-study directory:  bash scripts/build_beebs.sh

CLANG=~/testing/x7-collide/branch-clone/llvm-project/build/bin/clang
FLAGS="--target=riscv64-linux-gnu -menable-experimental-extensions -march=rv64gc_zicfilp1p0 -fcf-protection=branch -mcf-branch-label-scheme=func-sig -O2"
TOP=$(pwd)
MAKEDIR=$TOP/build/beebs-make
OUT=$TOP/build/beebs

rm -rf $MAKEDIR $OUT
mkdir -p $MAKEDIR $OUT
cd $MAKEDIR

# 1. BEEBS's own configure, for its riscv64 config (chip "generic" adds -std=gnu99,
#    board "none"). --disable-shared: libtool compiles each source once, without -fPIC.
#    -save-temps=obj keeps <tu>.bc (unoptimized IR) next to each object.
$TOP/src/beebs/configure --host=riscv64-linux-gnu --with-chip=generic --with-board=none \
    --disable-shared CC="$CLANG $FLAGS -save-temps=obj" > configure.log 2>&1
echo "configure exit code: $?"

# 2. Build. The benchmarks need only libc/libm, so they also link against the cross glibc.
make -k -j4 > make.log 2>&1
echo "make exit code: $?"
grep -E ' error:' make.log

# 3. Turn every bitcode file into text IR.
for bc in $(find src support -name '*.bc'); do
    llvm-dis-22 $bc -o ${bc%.bc}.ll
done

# 4. One folder per benchmark that linked (src/<b>/<b> exists), except "template",
#    BEEBS's empty skeleton for new benchmarks. When a library has its own flags,
#    libtool names the object lib<b>_la-<name>.o while -save-temps names the IR
#    <name>.ll, so strip the prefix to pair them. support/ holds main.c, board.c
#    and chip.c, which every benchmark links.
for dir in src/*/; do
    b=$(basename $dir)
    if [ ! -x $dir/$b ] || [ $b = template ]; then
        continue
    fi
    mkdir -p $OUT/$b/support
    for o in $dir*.o; do
        name=$(basename $o .o)
        name=${name##*_la-}
        cp $dir$name.ll $OUT/$b/$name.ll
        cp $o $OUT/$b/$name.o
    done
    for name in main board chip; do
        cp support/$name.ll $OUT/$b/support/$name.ll
        cp support/libsupport_la-$name.o $OUT/$b/support/$name.o
    done
done

echo -n "benchmarks: "
ls $OUT | wc -l
echo -n "translation units: "
find $OUT -name '*.ll' | wc -l
