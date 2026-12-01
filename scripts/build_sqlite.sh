#!/bin/bash
# build_sqlite.sh -- compile the SQLite amalgamation with the reference (func-sig) clang.
#
# Reads:  src/sqlite/sqlite3.c   (SQLite 3.54.1 amalgamation)
# Writes: build/sqlite/sqlite3.ll            optimized LLVM IR with the label metadata
#         build/sqlite/sqlite3.o             object file, func-sig scheme
#         build/sqlite/unlabeled/sqlite3.o   object file, unlabeled scheme (sanity check)
#
# Run from the funcsig-study directory:  bash scripts/build_sqlite.sh
set -e

CLANG=~/testing/x7-collide/branch-clone/llvm-project/build/bin/clang
FLAGS="--target=riscv64-linux-gnu -menable-experimental-extensions -march=rv64gc_zicfilp1p0 -fcf-protection=branch -O2"
SRC=src/sqlite/sqlite3.c
OUT=build/sqlite

mkdir -p $OUT/unlabeled

# 1. LLVM IR. -S -emit-llvm runs the same -O2 pipeline as -c, so the functions
#    in the IR match the functions in the object from step 2.
$CLANG $FLAGS -mcf-branch-label-scheme=func-sig -S -emit-llvm $SRC -o $OUT/sqlite3.ll

# 2. Object file with the func-sig scheme (this is what extract.py reads).
$CLANG $FLAGS -mcf-branch-label-scheme=func-sig -c $SRC -o $OUT/sqlite3.o

# 3. Object file with the unlabeled scheme, only for the sanity check below.
$CLANG $FLAGS -mcf-branch-label-scheme=unlabeled -c $SRC -o $OUT/unlabeled/sqlite3.o

# 4. Sanity check: count symbols whose first instruction is the landing pad
#    (lpad = "auipc zero, ..."). The backend ignores labels, so the two counts
#    should be equal.
echo -n "func-sig  landing-pad functions: "
llvm-objdump-22 -d -M no-aliases $OUT/sqlite3.o | grep -A1 -E '^[0-9a-f]+ <' | grep -c -E 'auipc\s+zero,'
echo -n "unlabeled landing-pad functions: "
llvm-objdump-22 -d -M no-aliases $OUT/unlabeled/sqlite3.o | grep -A1 -E '^[0-9a-f]+ <' | grep -c -E 'auipc\s+zero,'
