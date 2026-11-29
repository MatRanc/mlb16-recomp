#!/usr/bin/env python3
"""Equivalence test: the lifted bodies of memset (0x00A42468), Texture_FillLevel
(0x004F7A80) and adler32 (0x0090FE40), taken from the generated sources
before patching, against mlb_native_fill.h on randomized inputs. Compares the
whole guest memory image and r3.

Usage: test_native_fill.py <recompiled dir>   (needs c++; builds in a temp dir;
       MLB16_PS3RECOMP = ps3recomp checkout, default sibling ps3recomp-soa)
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

FUNCS = ["func_00A42468", "func_004F7A80", "func_0090FE40"]
HERE = pathlib.Path(__file__).resolve().parent
PS3RECOMP = pathlib.Path(os.environ.get("MLB16_PS3RECOMP", HERE.parents[2] / "ps3recomp-soa"))

MAIN = r'''
#undef vm_read8
#undef vm_read16
#undef vm_read32
#undef vm_read64
#undef vm_write8
#undef vm_write16
#undef vm_write32
#undef vm_write64
#include <sys/mman.h>
#include <random>
#include <vector>
#include <cstdio>
extern "C" {
uint8_t* vm_base; int vm_inline_ok = 1, vm_inline_st_ok = 1;
uint32_t ppu_vm_size = 0x4000000u, ppu_hle_inject_base = 0x3F00000u;
uint32_t g_barrier_sync_watch = 0, g_null_sweep_hi = 0;
const unsigned char* g_spu_coh_bits = nullptr;
}
/* Out-of-line accessors: only reached outside the inline range. */
uint8_t  vm_read8 (uint64_t a) { return vm_base[(uint32_t)a]; }
uint16_t vm_read16(uint64_t a) { uint16_t v; memcpy(&v, vm_base + (uint32_t)a, 2); return __builtin_bswap16(v); }
uint32_t vm_read32(uint64_t a) { uint32_t v; memcpy(&v, vm_base + (uint32_t)a, 4); return __builtin_bswap32(v); }
uint64_t vm_read64(uint64_t a) { uint64_t v; memcpy(&v, vm_base + (uint32_t)a, 8); return __builtin_bswap64(v); }
void vm_write8 (uint64_t a, uint8_t v)  { vm_base[(uint32_t)a] = v; }
void vm_write16(uint64_t a, uint16_t v) { v = __builtin_bswap16(v); memcpy(vm_base + (uint32_t)a, &v, 2); }
void vm_write32(uint64_t a, uint32_t v) { v = __builtin_bswap32(v); memcpy(vm_base + (uint32_t)a, &v, 4); }
void vm_write64(uint64_t a, uint64_t v) { v = __builtin_bswap64(v); memcpy(vm_base + (uint32_t)a, &v, 8); }

static const uint32_t MEM = 0x4000000u;
static uint8_t *A, *B;
static void be32(uint8_t* m, uint32_t ea, uint32_t v) { v = __builtin_bswap32(v); memcpy(m + ea, &v, 4); }
static void be16(uint8_t* m, uint32_t ea, uint16_t v) { v = __builtin_bswap16(v); memcpy(m + ea, &v, 2); }

typedef void (*lifted_fn)(ppu_context*);
typedef int (*native_fn)(ppu_context*, const ppu_mm*);
static int fails = 0, natives = 0;

/* Run lifted on A and native on B (fallback to lifted when it declines). */
static void run(const char* name, lifted_fn lf, native_fn nf, const ppu_context& in, int want_native)
{
    ppu_context ca = in, cb = in;
    vm_base = A; lf(&ca);
    vm_base = B; { const ppu_mm m = ppu_mm_take(); if (nf(&cb, &m)) natives++; else { if (want_native) { printf("%s: native declined\n", name); fails++; } lf(&cb); } }
    if (memcmp(A, B, MEM) != 0 || ca.gpr[3] != cb.gpr[3]) {
        size_t i = 0; while (i < MEM && A[i] == B[i]) i++;
        printf("%s MISMATCH r3 %llx vs %llx first diff at 0x%zx\n", name,
               (unsigned long long)ca.gpr[3], (unsigned long long)cb.gpr[3], i);
        fails++;
    }
}

int main()
{
    setenv("PS3RECOMP_NATIVE_FILL", "1", 1);
    A = (uint8_t*)mmap(0, MEM, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    B = (uint8_t*)mmap(0, MEM, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    std::mt19937 rng(12345);
    auto R = [&](uint32_t n) { return (uint32_t)(rng() % n); };
    for (uint32_t i = 0; i < MEM; i++) A[i] = (uint8_t)rng();
    memcpy(B, A, MEM);

    for (int t = 0; t < 300; t++) {   /* memset */
        ppu_context c; memset(&c, 0, sizeof c);
        const uint32_t n = t < 10 ? R(64) : 4096 + R(t < 200 ? 70000 : 3000000);
        c.gpr[3] = 0x10000 + R(MEM - 0x10000 - n - 16);
        c.gpr[4] = rng(); c.gpr[5] = n;
        run("memset", func_00A42468, mlbnf_memset, c, n >= 4096);
    }
    for (int t = 0; t < 400; t++) {   /* Texture_FillLevel */
        static const uint16_t fmts[] = { 2, 5, 7, 0xD, 0xE, 3, 0 };
        const uint32_t lvl = 0x20000 + R(0x100000) * 4, fs = 0x200000 + R(0x10000) * 4, hdr = 0x300000 + R(0x10000) * 4;
        const uint16_t fmt = fmts[R(7)];
        const int32_t cnt = t < 20 ? (int32_t)(R(64) - 8) : (int32_t)(R(t < 300 ? 200000 : 4000000));
        const int flags = R(4) == 0 ? 0 : (int)(R(4) << 3);
        const uint32_t base = 0x800000 + R(0x2000000);
        const uint16_t hw = (uint16_t)((rng() & ~0x18u) | flags);
        for (uint8_t* m : { A, B }) {
            be32(m, lvl, hdr); be32(m, lvl + 0x48, fs); be16(m, fs + 8, fmt);
            be16(m, hdr, hw); be32(m, hdr + 0xC, (uint32_t)cnt);
            be32(m, hdr + 0x14, base); be32(m, hdr + 0x50, base - hdr);
        }
        ppu_context c; memset(&c, 0, sizeof c); c.gpr[3] = lvl;
        run("fill_level", func_004F7A80, mlbnf_fill_level, c, 0);
    }
    for (int t = 0; t < 300; t++) {   /* adler32 */
        ppu_context c; memset(&c, 0, sizeof c);
        const uint32_t n = t < 10 ? R(64) : 4096 + R(t < 200 ? 60000 : 2000000);
        c.gpr[3] = 0x10000 + R(MEM - 0x10000 - n - 16); c.gpr[4] = n;
        if (t % 50 == 0) memset(A + c.gpr[3], t % 100 ? 0x80 : 0x7F, n), memcpy(B + c.gpr[3], A + c.gpr[3], n);
        run("adler", func_0090FE40, mlbnf_adler, c, n >= 1);
    }
    { /* an SPU reservation inside the range must send memset down the lifted path */
        static unsigned char bits[MEM >> 10]; g_spu_coh_bits = bits;
        ppu_context c; memset(&c, 0, sizeof c); c.gpr[3] = 0x100000; c.gpr[4] = 0x5A; c.gpr[5] = 65536;
        const uint32_t line = (0x100000 + 40000) >> 7; bits[line >> 3] |= 1u << (line & 7);
        vm_base = B; const ppu_mm m = ppu_mm_take();
        if (mlbnf_memset(&c, &m)) { printf("memset ignored an SPU reservation\n"); fails++; }
        g_spu_coh_bits = nullptr;
    }
    printf("native calls %d, failures %d\n", natives, fails);
    return fails != 0;
}
'''


def extract(src: str, fn: str) -> str:
    i = src.index(f"void {fn}(ppu_context* ctx) {{\n")
    j = src.index("\n}\n", i)
    body = src[i:j + 3]
    if "MLB_NATIVE_FILL" in body:
        raise SystemExit(f"{fn} is already patched; run the test on an unpatched tree")
    return body


def main() -> int:
    rec = pathlib.Path(sys.argv[1])
    files = sorted(rec.glob("ppu_recomp_*.cpp"))
    bodies, preamble = {}, None
    for f in files:
        s = f.read_text()
        for fn in FUNCS:
            if fn not in bodies and f"void {fn}(ppu_context* ctx) {{\n" in s:
                bodies[fn] = extract(s, fn)
                if preamble is None:
                    preamble = s[:re.search(r"^void func_", s, re.M).start()]
    missing = [fn for fn in FUNCS if fn not in bodies]
    if missing:
        raise SystemExit(f"not found: {missing}")
    with tempfile.TemporaryDirectory() as d:
        t = pathlib.Path(d) / "t.cpp"
        t.write_text(preamble + '#include "mlb_native_fill.h"\n' + "".join(bodies.values()) + MAIN)
        exe = pathlib.Path(d) / "t"
        cmd = ["c++", "-std=c++20", "-O2", "-march=native", "-w", "-I", str(rec), "-I", str(HERE), "-I", str(PS3RECOMP / "runtime" / "ppu"), "-I", str(PS3RECOMP / "include"),
               str(t), "-o", str(exe)]
        subprocess.run(cmd, check=True)
        return subprocess.run([str(exe)]).returncode


if __name__ == "__main__":
    sys.exit(main())
