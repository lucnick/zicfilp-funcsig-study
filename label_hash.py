# label_hash.py -- Python copy of the func-sig label hash from the reference
# branch (llvm/lib/Support/RISCVISAUtils.cpp, zicfilpFuncSigHash, commit b3a7b9f).
#
# Reads nothing, writes nothing. Run it directly to check the test vectors:
#   python3 label_hash.py
# Other scripts import label() from here to cross-check the compiler's labels.

import hashlib

# Expected labels: two from LLVM's unit tests, three seen in the branch's IR output.
TEST_VECTORS = [
    ("FiiPPcE", 853561),     # LLVM unit test: main(int, char**)
    ("20412333", 0x60270),   # LLVM unit test: low 20 bits are zero, so it retries
    ("FviE", 374765),        # void(int), from our toy compile
    ("FvPFviEE", 117192),    # void(void (*)(int)), from our toy compile
    ("FiiE", 566246),        # int(int), from our toy compile
]


def label(sig):
    # The MD5 digest read as one little-endian 128-bit number
    # (LLVM's MD5Result::low()/high() read the bytes little-endian).
    h = int.from_bytes(hashlib.md5(sig.encode()).digest(), "little")
    # Use the low 20 bits; if they are all zero, shift right 20 and try again.
    while h:
        if h & 0xFFFFF:
            return h & 0xFFFFF
        h >>= 20
    # Only reached if the whole digest is zero.
    return int.from_bytes(hashlib.md5(b"RISC-V").digest(), "little") & 0xFFFFF


if __name__ == "__main__":
    failures = 0
    for sig, expected in TEST_VECTORS:
        got = label(sig)
        if got == expected:
            status = "ok"
        else:
            status = "FAIL"
            failures += 1
        print(status, sig, got, hex(got), "expected", expected)
    if failures:
        print(failures, "test vector(s) failed")
    else:
        print("all", len(TEST_VECTORS), "test vectors pass")
