# extract.py -- join the func-sig labels in the LLVM IR with the landing pads in the object files.
#
# Usage:  python3 extract.py <program>          e.g.  python3 extract.py sqlite
#         python3 extract.py beebs/<benchmark>  reads build/beebs/<benchmark>, writes data/beebs/
# Reads:  every <tu>.ll under PROGRAMS[program], plus the <tu>.o next to it
# Writes: data/<program>.csv with columns
#           program, tu, function, demangled, signature, label, has_lpad, kind, in_vtable
#
# kind = "define": a function defined in this TU. signature and label come from the
#   IR metadata (!riscv_lpad_func_sig / !riscv_lpad_label); has_lpad comes from the
#   object: is the function's first instruction "auipc zero, ..." (the lpad encoding)?
# kind = "declare": a labeled function this TU uses but does not define (another TU,
#   or a library such as libc). has_lpad is 0 because it is not in this object.
# kind = "alias": another name for a function defined in this TU (same address, so
#   not a separate landing pad). Only used to know which names the program defines.
# in_vtable = 1 if the function appears in a C++ vtable (@_ZTV...) in any TU of the
#   program, i.e. it is a virtual function. Always 0 for C.
# Prints sanity counts at the end.

import csv
import glob
import os
import re
import subprocess
import sys

from label_hash import label as python_label

OBJDUMP = "llvm-objdump-22"
CXXFILT = "llvm-cxxfilt-22"
DATA_DIR = "data"

# Folder holding each program's <tu>.ll / <tu>.o pairs.
PROGRAMS = {
    "sqlite": "build/sqlite",
    "redis": "build/redis",
    "leveldb": "build/leveldb",
    "nginx": "build/nginx",
}

# IR patterns
FUNC_RE = re.compile(r'^(define|declare) .*?@("[^"]*"|[-\w$.]+)\(')   # kind, function name
MERGED_RE = re.compile(r'^define (linkonce_odr|linkonce|weak_odr|weak) ')  # linker keeps one copy
ALIAS_RE = re.compile(r'^@("[^"]*"|[-\w$.]+) = [a-z_ ]*alias ')      # e.g. C++ D1 -> D2
VTABLE_ENTRY_RE = re.compile(r'ptr @("[^"]*"|[-\w$.]+)')              # entries of an @_ZTV line
SIG_ATTACH_RE = re.compile(r'!riscv_lpad_func_sig !(\d+)')
LABEL_ATTACH_RE = re.compile(r'!riscv_lpad_label !(\d+)')
MD_STRING_RE = re.compile(r'^!(\d+) = !\{!"(.*)"\}$')                 # !8 = !{!"FviE"}
MD_INT_RE = re.compile(r'^!(\d+) = !\{i32 (\d+)\}$')                  # !9 = !{i32 374765}

# objdump patterns
SYMBOL_RE = re.compile(r'^[0-9a-f]+ <(.+)>:$')                        # 0000000000000002 <a>:
INSN_RE = re.compile(r'^\s+[0-9a-f]+:\s')                             #        2: 00000017 ...
LPAD_RE = re.compile(r'\sauipc\s+zero,')


def read_ir(path):
    # Returns two dicts {function name: [signature, label, merged]}, one for define
    # lines and one for declare lines, a list of alias names, and the set of function
    # names found in vtables. Signature and label are "" when there is no metadata.
    # merged is True for linkonce/weak functions (C++ inline functions and template
    # instances), which many TUs emit but the linker keeps only once. Aliases (e.g. a
    # C++ D1 destructor that is the same code as D2) share their target's address, so
    # they are not separate landing pads.
    attached = {}   # name -> [kind, signature node, label node, merged]
    strings = {}    # node number -> string
    ints = {}       # node number -> int as text
    aliases = []
    in_vtable = set()
    with open(path) as f:
        for line in f:
            if line.startswith("@_ZTV"):     # vtable: one line listing its functions
                for m in VTABLE_ENTRY_RE.finditer(line):
                    in_vtable.add(m.group(1).strip('"'))
            elif line.startswith("@"):
                m = ALIAS_RE.match(line)
                if m:
                    aliases.append(m.group(1).strip('"'))
            if line.startswith("define ") or line.startswith("declare "):
                m = FUNC_RE.match(line)
                name = m.group(2).strip('"')
                if name.startswith("\\01"):    # "\01" means "use this name exactly"
                    name = name[3:]
                sig = SIG_ATTACH_RE.search(line)
                lab = LABEL_ATTACH_RE.search(line)
                attached[name] = [m.group(1),
                                  sig.group(1) if sig else None,
                                  lab.group(1) if lab else None,
                                  bool(MERGED_RE.match(line))]
            elif line.startswith("!"):
                m = MD_STRING_RE.match(line)
                if m:
                    strings[m.group(1)] = m.group(2)
                m = MD_INT_RE.match(line)
                if m:
                    ints[m.group(1)] = m.group(2)
    defines = {}
    declares = {}
    for name in attached:
        kind, sig_node, label_node, merged = attached[name]
        entry = [strings.get(sig_node, ""), ints.get(label_node, ""), merged]
        if kind == "define":
            defines[name] = entry
        else:
            declares[name] = entry
    return defines, declares, aliases, in_vtable


def read_object(path):
    # Returns {symbol name: True/False}: is the symbol's first instruction an lpad?
    out = subprocess.run([OBJDUMP, "-d", "-M", "no-aliases", path],
                         capture_output=True, text=True, check=True).stdout
    first_is_lpad = {}
    current = None
    for line in out.splitlines():
        m = SYMBOL_RE.match(line)
        if m:
            current = m.group(1)
        elif current is not None and INSN_RE.match(line):
            first_is_lpad[current] = bool(LPAD_RE.search(line))
            current = None
    return first_is_lpad


def check_label(tu, name, signature, label, counts):
    # The compiler's label must equal our Python hash of the signature.
    if signature and int(label) != python_label(signature):
        counts["label_mismatch"] += 1
        print("label mismatch:", tu, name, signature, label)


def demangle(names):
    out = subprocess.run([CXXFILT], input="\n".join(names) + "\n",
                         capture_output=True, text=True, check=True).stdout
    lines = out.splitlines()
    if len(lines) != len(names):
        sys.exit("llvm-cxxfilt returned the wrong number of lines")
    return lines


def main():
    program = sys.argv[1]
    if program.startswith("beebs/"):
        folder = "build/" + program      # one folder per BEEBS benchmark
    else:
        folder = PROGRAMS[program]
    rows = []
    counts = {"tus": 0, "defines": 0, "inlined_or_removed": 0, "merged_copies_skipped": 0,
              "lpad_functions": 0, "lpad_not_in_ir": 0, "declares_with_label": 0,
              "aliases": 0, "label_mismatch": 0, "in_vtable": 0}
    merged_seen = set()   # linkonce/weak functions already taken from an earlier TU
    virtual = set()       # functions in some vtable; a vtable may be in another TU

    for ll_path in sorted(glob.glob(folder + "/**/*.ll", recursive=True)):
        obj_path = ll_path[:-3] + ".o"
        if not os.path.exists(obj_path):
            print("no object for", ll_path)
            continue
        tu = os.path.relpath(ll_path, folder)[:-3]
        defines, declares, aliases, in_vtable = read_ir(ll_path)
        virtual.update(in_vtable)
        obj = read_object(obj_path)
        counts["tus"] += 1

        for name in sorted(defines):
            signature, label, merged = defines[name]
            counts["defines"] += 1
            if name not in obj:
                counts["inlined_or_removed"] += 1
            elif merged:
                # Keep only the first copy with code, as the linker does.
                if name in merged_seen:
                    counts["merged_copies_skipped"] += 1
                    continue
                merged_seen.add(name)
            check_label(tu, name, signature, label, counts)
            has_lpad = int(obj.get(name, False))
            counts["lpad_functions"] += has_lpad
            rows.append([program, tu, name, signature, label, has_lpad, "define"])

        # Landing-pad functions in the object that have no define in the IR.
        for name in sorted(obj):
            if obj[name] and name not in defines and name not in aliases:
                counts["lpad_not_in_ir"] += 1
                counts["lpad_functions"] += 1
                print("lpad but no IR define:", tu, name)
                rows.append([program, tu, name, "", "", 1, "define"])

        # Labeled functions used here but defined elsewhere. Intrinsics and
        # compiler-generated library calls carry no label, so they are skipped.
        for name in sorted(declares):
            signature, label, merged = declares[name]
            if signature:
                counts["declares_with_label"] += 1
                check_label(tu, name, signature, label, counts)
                rows.append([program, tu, name, signature, label, 0, "declare"])

        # Aliases: recorded so the analysis knows these names are defined in the program.
        for name in sorted(aliases):
            counts["aliases"] += 1
            rows.append([program, tu, name, "", "", 0, "alias"])

    names = []
    for row in rows:
        names.append(row[2])
    demangled = demangle(names)

    out_path = os.path.join(DATA_DIR, program + ".csv")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["program", "tu", "function", "demangled", "signature", "label",
                         "has_lpad", "kind", "in_vtable"])
        for i in range(len(rows)):
            is_virtual = int(rows[i][2] in virtual)
            counts["in_vtable"] += is_virtual
            writer.writerow(rows[i][:3] + [demangled[i]] + rows[i][3:] + [is_virtual])

    print("wrote", out_path)
    for key in counts:
        print(" ", key, counts[key])


main()
