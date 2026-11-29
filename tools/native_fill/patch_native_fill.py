#!/usr/bin/env python3
"""Hook the native memset / Texture_FillLevel / adler32 fast paths
(mlb_native_fill.h) into the lifted PPU sources.

Each hooked function gets one line after PPU_MM_SNAP that returns early when
the native helper handled the call; otherwise the lifted body runs unchanged.
The header is copied next to the generated sources. Gated at run time by
PS3RECOMP_NATIVE_FILL (default off). See docs/notes/intro-video-hitches.md.

Usage: patch_native_fill.py <recompiled dir>   (idempotent)
"""
import pathlib
import shutil
import sys

HEADER = "mlb_native_fill.h"
TAG = "/* MLB_NATIVE_FILL */"
INCLUDE = '#include "ppu_recomp.h"\n'
HOOKS = {
    "func_00A42468": "mlbnf_memset",
    "func_004F7A80": "mlbnf_fill_level",
    "func_0090FE40": "mlbnf_adler",
}


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    rec = pathlib.Path(sys.argv[1])
    src_hdr = pathlib.Path(__file__).with_name(HEADER)
    shutil.copyfile(src_hdr, rec / HEADER)
    todo = dict(HOOKS)
    for f in sorted(rec.glob("ppu_recomp_*.cpp")):
        s = orig = f.read_text()
        hit = [fn for fn in todo if f"void {fn}(ppu_context* ctx) {{\n" in s]
        if not hit:
            continue
        for fn in hit:
            head = f"void {fn}(ppu_context* ctx) {{\n    PPU_MM_SNAP\n"
            if head not in s:
                print(f"patch_native_fill: {f.name}: {fn} has no PPU_MM_SNAP head", file=sys.stderr)
                return 1
            if head + "    " + TAG not in s:
                s = s.replace(head, head + f"    {TAG} if ({todo[fn]}(ctx, &_mm)) return;\n", 1)
                print(f"patch_native_fill: {f.name}: hooked {fn}")
            else:
                print(f"patch_native_fill: {f.name}: {fn} already hooked")
            del todo[fn]
        if f'#include "{HEADER}"' not in s:
            if INCLUDE not in s:
                print(f"patch_native_fill: {f.name}: no ppu_recomp.h include", file=sys.stderr)
                return 1
            s = s.replace(INCLUDE, INCLUDE + f'#include "{HEADER}"  {TAG}\n', 1)
        if s != orig:  # keep mtimes (and ninja) quiet on a re-run
            f.write_text(s)
    if todo:
        print(f"patch_native_fill: not found: {', '.join(todo)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
