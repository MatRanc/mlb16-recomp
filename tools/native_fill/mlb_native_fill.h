/* Native fast paths for three hot guest loops that stall the intro video
 * (mlb16-recomp/docs/notes/intro-video-hitches.md):
 *
 *   0x00A42468  memset                     ~15 ms on ppu main at video start
 *   0x004F7A80  Texture_FillLevel          ~8.5 ms on ppu main at video start
 *   0x0090FE40  adler32 (signed bytes)     ~55 ms on ppu main after the video
 *
 * Included by the generated PPU sources that tools/native_fill/patch_native_fill.py
 * patches. Each helper returns 1 when it did the whole job and 0 to let the
 * lifted body run unchanged. They only take ranges the inline store/load fast
 * path (ppu_recomp.h, vm_mm_st_ok / vm_mm_ok) would also take for every byte,
 * so a store diagnostic, a null-page sweep or an SPU reservation in the range
 * sends the call down the lifted path exactly as before. Texture page-dirty
 * tracking is page-protection based, so a host memset faults the same way a
 * lifted store does.
 *
 * Off unless PS3RECOMP_NATIVE_FILL=1 (tools/ab/game_env.sh turns it on). */
#ifndef MLB_NATIVE_FILL_H
#define MLB_NATIVE_FILL_H

#include <stdlib.h>
#include <string.h>

/* Below this the lifted loop costs microseconds; leave it alone. */
#define MLBNF_MIN_BYTES 4096u

static inline int mlbnf_on(void)
{
    static int v = -1;
    if (v < 0) { const char* e = getenv("PS3RECOMP_NATIVE_FILL"); v = (e && *e && *e != '0') ? 1 : 0; }
    return v;
}

/* [ea, ea + n), n > 0: every byte would take the inline store fast path. */
static inline int mlbnf_st_range_ok(const ppu_mm* m, uint32_t ea, uint32_t n)
{
    if (!vm_mm_in(m->st_span, ea, n)) return 0;
    if ((g_barrier_sync_watch | g_null_sweep_hi) != 0) return 0;
    const unsigned char* bits = g_spu_coh_bits;
    if (bits) {
        const uint32_t last = (uint32_t)((ea + (uint64_t)n - 1) >> 7);
        for (uint32_t l = ea >> 7; l <= last; l++)
            if ((bits[l >> 3] >> (l & 7)) & 1u) return 0;
    }
    return 1;
}

/* memset(r3 = dst, r4 = byte, r5 = n). The lifted body leaves r3 = dst. */
static inline int mlbnf_memset(ppu_context* ctx, const ppu_mm* m)
{
    const uint32_t dst = (uint32_t)ctx->gpr[3];
    const uint32_t n = (uint32_t)ctx->gpr[5];
    if (n < MLBNF_MIN_BYTES || !mlbnf_on() || !mlbnf_st_range_ok(m, dst, n)) return 0;
    memset(m->vb + dst, (int)(uint8_t)ctx->gpr[4], n);
    return 1;
}

/* Texture_FillLevel(r3 = level). Same reads and branch order as the lifted
 * body; any case it does not fill natively falls back to it (the reads have
 * no side effects, so doing them twice is harmless). */
static inline int mlbnf_fill_level(ppu_context* ctx, const ppu_mm* m)
{
    if (!mlbnf_on()) return 0;
    const uint32_t lvl = (uint32_t)ctx->gpr[3];
    if (lvl == 0) return 0;
    const uint32_t fmt = vm_read16_mm(m, (uint32_t)(vm_read32_mm(m, lvl + 0x48u) + 0x8u));
    const uint32_t hdr = vm_read32_mm(m, lvl);
    if (hdr == 0) return 0;
    const uint32_t flags = vm_read16_mm(m, hdr) & 0x18u;
    const int32_t cnt = (int32_t)vm_read32_mm(m, hdr + 0xCu);
    const uint32_t base = flags ? vm_read32_mm(m, hdr + 0x14u)
                                : (uint32_t)(hdr + vm_read32_mm(m, hdr + 0x50u));
    if (base == 0 || cnt <= 0) return 0;

    uint32_t bytes;
    if (fmt == 7) bytes = (uint32_t)(cnt >> 4) * 16u;
    else if (fmt == 5 || fmt == 0xD) bytes = (uint32_t)(cnt >> 3) * 8u;
    else if (fmt == 2) bytes = (uint32_t)(cnt >> 2) * 4u;
    else if (fmt == 0xE) bytes = (uint32_t)cnt;
    else return 0;
    if (bytes < MLBNF_MIN_BYTES || !mlbnf_st_range_ok(m, base, bytes)) return 0;

    uint8_t* p = m->vb + base;
    if (fmt == 7) {
        /* guest words FFFFFFFF FFFFFFFF 00000000 00000000 per 16 bytes */
        static const uint8_t pat[16] = { 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF,
                                         0, 0, 0, 0, 0, 0, 0, 0 };
        for (uint32_t i = 0; i < bytes; i += 16) memcpy(p + i, pat, 16);
    } else if (fmt == 2) {
        static const uint8_t pat[4] = { 0xFF, 0, 0, 0 };   /* big-endian 0xFF000000 */
        for (uint32_t i = 0; i < bytes; i += 4) memcpy(p + i, pat, 4);
    } else {
        memset(p, 0, bytes);
    }
    /* void, but leave r3 where the lifted loops do: the word loops advance it,
     * the byte loop (0xE) indexes from it. */
    ctx->gpr[3] = fmt == 0xE ? base : base + bytes;
    return 1;
}

/* adler32(r3 = buf, r4 = len) as the guest computes it: signed bytes (extsb),
 * 64-bit sums, 5550-byte blocks, each reduced with a 32-bit divwu by 65521.
 * Within a block the sums are exact integers: a += S, b += c*a0 + sum (c-i)*s_i. */
static inline int mlbnf_adler(ppu_context* ctx, const ppu_mm* m)
{
    const uint32_t buf = (uint32_t)ctx->gpr[3];
    const int32_t len = (int32_t)ctx->gpr[4];
    /* read-only and exact at any length, so no size floor (zlib feeds it in small chunks) */
    if (len <= 0 || !mlbnf_on() || !vm_mm_in(m->ld_span, buf, (uint32_t)len))
        return 0;
    const int8_t* s = (const int8_t*)(m->vb + buf);
    uint64_t a = 1, b = 0;
    uint32_t left = (uint32_t)len;
    while ((int32_t)left > 0) {
        const uint32_t c = left > 0x15AEu ? 0x15AEu : left;
        int64_t S = 0, W = 0;
        for (uint32_t i = 0; i < c; i++) { const int64_t v = s[i]; S += v; W += (int64_t)(c - i) * v; }
        b += (uint64_t)c * a + (uint64_t)W;
        a += (uint64_t)S;
        s += c;
        left -= c;
        const uint32_t qa = (uint32_t)a / 0xFFF1u, qb = (uint32_t)b / 0xFFF1u;
        a -= (uint64_t)((int64_t)(int32_t)qa * 0xFFF1);
        b -= (uint64_t)((int64_t)(int32_t)qb * 0xFFF1);
    }
    ctx->gpr[3] = (uint64_t)((((uint32_t)b & 0xFFFFu) << 16) | (uint32_t)a);
    return 1;
}

#endif /* MLB_NATIVE_FILL_H */
