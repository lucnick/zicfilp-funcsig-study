# funcsig-study

Measures the RISC-V Zicfilp **func-sig** landing-pad label scheme on real C/C++ programs
(EEL 4930/5934 term project, University of Florida).

Zicfilp requires every indirect call or jump to land on an `lpad` instruction. Today every
landing pad is `lpad 0`, so any landing-pad function is a valid target of any indirect call.
The proposed func-sig scheme labels each landing pad with a 20-bit hash of the function's type
signature. This project compiles real programs with the reference implementation and measures
how much that would restrict an attacker:

1. **Class sizes.** How many functions share each label, compared with today's single `lpad 0` class?
2. **Collisions.** How often do distinct signatures collide in the 20-bit label space, compared with the birthday estimate?
3. **C++ class erasure.** What does func-sig's dropping of the class from C++ method signatures cost?

## Results at a glance

| Program | Landing-pad functions (`lpad 0` class) | Typical func-sig class* | Largest class | Colliding pairs (expected) |
|---|---|---|---|---|
| SQLite 3.54.1 (C) | 636 | 4 | 99 | 0 (0.04) |
| Redis 8.12.0 (C) | 5,933 | 3 | 436 | 2 (3.98) |
| LevelDB 1.23 (C++) | 647 | 3 | 108 | 0 (0.06) |
| nginx 1.30.8 (C) | 1,100 | 11 | 122 | 0 (0.09) |

\* Function-weighted median: half of all landing-pad functions are in a class this size or smaller.

80 BEEBS benchmarks have a median of 9 landing-pad functions. Full tables are in `results/`.

## Repository layout

| Path | Contents |
|---|---|
| `scripts/build_<program>.sh` | Compile one program with the reference clang. Keeps the LLVM IR (`.ll`) and object file (`.o`) of every source file in `build/<program>/` |
| `extract.py` | Joins labels from the IR with landing pads from the objects. Writes `data/<program>.csv` (one row per function per source file) |
| `label_hash.py` | Python copy of the branch's label hash. `extract.py` uses it to re-check every label |
| `analyze.py` | Class sizes and collisions → `results/metrics.md` |
| `erasure.py` | C++ class erasure (LevelDB) → `results/erasure.md` |
| `farkhani.py` | Case study: the Farkhani et al. nginx call under func-sig → `results/farkhani.md` |
| `beebs.py` | BEEBS benchmarks vs the real programs → `results/beebs.md` |
| `plots.py` | The four figures → `results/*.png` |
| `data/` | Extracted CSVs: `data/<program>.csv`, `data/beebs/<benchmark>.csv` |
| `results/` | Script outputs: tables (`.md`) and figures (`.png`) |

`src/` (program sources) and `build/` (compiler output, ~315 MB) are not included. The steps
below recreate them.

## Requirements

Tested on Ubuntu 24.04 (WSL2).

- **Reference clang:** [llvm/llvm-project PR #111661](https://github.com/llvm/llvm-project/pull/111661),
  branch `zicfilp-calc-func-sig-label` of
  [mylai-mtk/llvm-project](https://github.com/mylai-mtk/llvm-project/tree/zicfilp-calc-func-sig-label),
  commit `b3a7b9f4bd6d65f837b3cc9e4a0e0bd6fdede6ab`.
- **LLVM 22 tools** from [apt.llvm.org](https://apt.llvm.org): `llvm-objdump-22`, `llvm-dis-22`,
  `llvm-cxxfilt-22`, and `clang-22` (used for nginx's configure and LevelDB's CMake step).
- **RISC-V cross headers and libraries:** `sudo apt install libc6-dev-riscv64-cross gcc-riscv64-linux-gnu g++-riscv64-linux-gnu`
- `cmake` (LevelDB), `python3` (standard library only), and `python3-matplotlib` (`plots.py` only).

## Reproducing

Run every command from the `funcsig-study/` directory.

**1. Build the reference clang.** A minimal build is enough: clang, RISC-V target only.

```bash
git clone -b zicfilp-calc-func-sig-label https://github.com/mylai-mtk/llvm-project.git
cd llvm-project && git checkout b3a7b9f4bd6d65f837b3cc9e4a0e0bd6fdede6ab
cmake -S llvm -B build -G Ninja -DCMAKE_BUILD_TYPE=Release \
      -DLLVM_ENABLE_PROJECTS=clang -DLLVM_TARGETS_TO_BUILD=RISCV
ninja -C build -j4 clang      # -j4: higher values can run out of memory
```

Then set `CLANG=` (and `CLANGXX=` in `build_leveldb.sh`) at the top of each build script to
point to your `build/bin/clang` (or `clang++`).

**2. Get the program sources into `src/`.**

| Program | Source | Put it in |
|---|---|---|
| SQLite 3.54.1 | [sqlite-amalgamation-3540100.zip](https://www.sqlite.org/2026/sqlite-amalgamation-3540100.zip) | `src/sqlite/` (contains `sqlite3.c`) |
| Redis 8.12.0 | [redis-8.12.0.tar.gz](https://download.redis.io/releases/redis-8.12.0.tar.gz) | `src/redis/` |
| LevelDB 1.23 | `git clone --depth 1 --branch 1.23 https://github.com/google/leveldb.git` | `src/leveldb/` |
| nginx 1.30.8 | [nginx-1.30.8.tar.gz](https://nginx.org/download/nginx-1.30.8.tar.gz) | `src/nginx/` |
| BEEBS | `git clone https://github.com/mageec/beebs`, then `git checkout 049ded9` | `src/beebs/` |

**3. Compile, extract, analyze.**

```bash
for p in sqlite redis leveldb nginx beebs; do bash scripts/build_$p.sh; done
for p in sqlite redis leveldb nginx; do python3 extract.py $p; done
for d in build/beebs/*/; do python3 extract.py beebs/$(basename $d); done
python3 label_hash.py        # optional: checks the hash against known labels
python3 analyze.py && python3 erasure.py && python3 farkhani.py && python3 beebs.py && python3 plots.py
```

Expected warnings: nginx's final link fails because there are no riscv64 PCRE2, zlib or libcrypt
libraries. Every object file is still built, and the objects are all the analysis needs.

## How the data is obtained

The reference branch computes a func-sig label for each function and attaches it to the LLVM IR
as metadata (`!riscv_lpad_func_sig`, `!riscv_lpad_label`). The backend ignores it and still emits
`lpad 0`. So `extract.py` joins two compiler outputs:

- **Labels** from the IR: each function's signature string (e.g. `FviE` = `void(int)`) and its 20-bit label.
- **Landing pads** from the disassembled object (`llvm-objdump`): whether the function's first
  instruction is `auipc zero, …` (the encoding of `lpad`). These functions are the target set,
  because the IR alone overcounts: some functions are inlined away or never emitted.

Nothing is executed. The question is which functions an overwritten pointer *could* reach, and
that depends on the compiled code, not on a particular run.

CSV columns:

| Column | Meaning |
|---|---|
| `program`, `tu` | Program, and the source file (translation unit) the row comes from |
| `function`, `demangled` | Symbol name, and its readable form (C++) |
| `signature`, `label` | func-sig signature string and its 20-bit label (decimal); empty if the function has no metadata |
| `has_lpad` | 1 if the function starts with a landing pad, i.e. is a legal indirect-call target |
| `kind` | `define` (code in this file), `declare` (used here, defined elsewhere, e.g. libc), `alias` (second name for code in this file) |
| `in_vtable` | 1 if the function appears in a C++ vtable (a virtual method) |

**Checks**
- Every compiler label equals `label_hash.py`'s hash of its signature (0 mismatches).
- Landing-pad counts match the linked binaries: LevelDB and all 80 BEEBS benchmarks exactly; Redis
  5,890 in the binary vs 5,933 in the objects (the linker leaves out 43 unused library functions).
- SQLite objects built with func-sig and with unlabeled are byte-for-byte identical.

## Scope and limitations

- The study measures labels as **computed** by the frontend at commit `b3a7b9f`, not protection
  enforced by hardware. No compiler emits labeled landing pads or call-site label loads yet.
- Libraries (libc) were not compiled. Library functions appear only where a program declares them,
  so the label space used for collisions is a lower bound.
- Four real programs (one in C++), `-O2` only.

## References

- Zicfilp specification: [riscv/riscv-cfi, `cfi_forward.adoc`](https://github.com/riscv/riscv-cfi)
- RISC-V psABI func-sig mangling draft: [riscv-non-isa/riscv-elf-psabi-doc PR #434](https://github.com/riscv-non-isa/riscv-elf-psabi-doc/pull/434)
- Reference implementation: [llvm/llvm-project PR #111661](https://github.com/llvm/llvm-project/pull/111661)
- BEEBS: Pallister, Hollis, Bennett, *BEEBS: Open Benchmarks for Energy Measurements on Embedded Platforms*, [arXiv:1308.5174](http://arxiv.org/abs/1308.5174)
