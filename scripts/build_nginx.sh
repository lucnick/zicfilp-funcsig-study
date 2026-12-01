#!/bin/bash
# build_nginx.sh -- compile nginx (default modules) with the reference clang.
#
# Reads:  src/nginx/         (nginx 1.30.8 stable, PGP signature checked)
# Writes: build/nginx/       nginx's --builddir: configure output, configure.log, make.log,
#                            and <path>/<tu>.ll and <tu>.o for every nginx source file
#
# Run from the funcsig-study directory:  bash scripts/build_nginx.sh
# The final link fails (there are no riscv64 PCRE2/zlib/libcrypt libraries here), which
# is fine: every object is built, as for the other programs.

CLANG=~/testing/x7-collide/branch-clone/llvm-project/build/bin/clang
FLAGS="--target=riscv64-linux-gnu -menable-experimental-extensions -march=rv64gc_zicfilp1p0 -fcf-protection=branch -mcf-branch-label-scheme=func-sig -O2"
TOP=$(pwd)
OUT=$TOP/build/nginx

rm -rf $OUT
mkdir -p $OUT
cd $TOP/src/nginx

# 1. Configure natively (host clang-22), only to generate build/nginx/ngx_auto_config.h,
#    ngx_modules.c and the Makefile, as for LevelDB's port_config.h. Default modules,
#    so PCRE2 (rewrite) and zlib (gzip) are used; like libc they stay external libraries.
#    A real cross configure (branch clang, tests run under qemu) gives the same header
#    apart from PCRE2/zlib/crypt, which it cannot find for riscv64 (checked by diffing the two headers).
./configure --with-cc=clang-22 --builddir=$OUT > $OUT/configure.log 2>&1
echo "configure exit code: $?"

# 2. configure reads the machine type from the host's "uname -m" (x86_64). Use what
#    auto/os/conf sets for riscv64 instead: NGX_ALIGNMENT 16, not NGX_HAVE_NONALIGNED
#    (the cache line is 64 bytes for both). Both only change code inside functions.
sed -i -e 's/NGX_HAVE_NONALIGNED  1/NGX_ALIGNMENT  16/' -e 's/NGX_HAVE_NONALIGNED/NGX_ALIGNMENT/' \
    $OUT/ngx_auto_config.h
grep -c 'NGX_HAVE_NONALIGNED' $OUT/ngx_auto_config.h

# 3. Build with the branch clang. -save-temps=obj keeps <tu>.bc (unoptimized IR) next to
#    each <tu>.o. CFLAGS replaces configure's "-O -Werror -g ...": -O2 as for the other
#    programs, and no -Werror (compiling the preprocessed file loses macro context).
make -k -j4 CC="$CLANG $FLAGS -save-temps=obj" CFLAGS="-O2" > $OUT/make.log 2>&1
echo "make exit code: $? (nonzero expected: the link fails)"
grep -E ' error:|undefined reference|cannot find' $OUT/make.log | sort | uniq -c

# 4. Turn every bitcode file into text IR.
for bc in $(find $OUT -name '*.bc'); do
    llvm-dis-22 $bc -o ${bc%.bc}.ll
done

echo -n "objects: "
find $OUT -name '*.o' | wc -l
echo -n "IR files: "
find $OUT -name '*.ll' | wc -l
