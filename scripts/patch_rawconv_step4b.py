#!/usr/bin/env python3
"""
Step 4B in-place ARM64 patch for Sony libexcal_raw_conv_plugin.so (pdx206).

Fixes cross-session Use-After-Free (UAF) crash in excalibur::RawConv::onPrivateResultEvt
(0x1c544) caused by excalibur::RawConv::doStop() (0xdb18..0xdb60) failing to drain
residual nodes in mRawConvInfoList (this + 0x808).

Strategy:
  1. At 0xdb50 (originally `strh wzr, [x19, #1820]`), branch to RX code cave 0x2d780.
  2. In the code cave (0x2d780..0x2d7f7, 30 instructions = 120 bytes):
     - Execute `strh wzr, [x19, #1820]` (clear isStarted / isRequestStop).
     - Fast path: if mRawConvInfoList.mCount ([x19, #2216]) == 0, return immediately
       to 0xdb54 without taking any lock.
     - Slow path (residual nodes exist): acquire AutoLock(x19 + 0x810), loop over
       mHead ([x21, #168]), save info = node->data ([x1, #8]), call list->vtable[16]
       (0x20874) to unlink and delete the Node, then free RawConvInfo* via
       PAL_MemFreeEx(info, 0) WITHOUT dereferencing info->buf (ImageBuf* may be UAF).
     - Release AutoLock and branch back to 0xdb54.
"""

import argparse
import hashlib
import pathlib
import struct

EXPECTED_ORIG_SHA256 = "22646811ed01be57057f910b0c03fdfcadb0c93c7550f02140465659ad55b637"
EXPECTED_PATCHED_SHA256 = "d03dc88896bdbb592a22be5be0625f622af972a92632add3261b3900d3d52f1f"
EXPECTED_SIZE = 200056
EXPECTED_DIFF_BYTES = 118

HOOK_ADDR = 0xDB50
HOOK_ORIG_INSN = 0x790E3A7F  # db50: strh wzr, [x19, #1820]
HOOK_RET_ADDR = 0xDB54

CAVE_ADDR = 0x2D780  # inside zero-filled RX PT_LOAD tail (0x2d770..0x2e000)

AUTOLOCK_CTOR_PLT = 0x2D230
AUTOLOCK_DTOR_PLT = 0x2D240
PAL_MEMFREE_EX_PLT = 0x2D300


def enc_b(pc: int, target: int) -> int:
    off = target - pc
    assert off % 4 == 0 and -(1 << 27) <= off < (1 << 27)
    return 0x14000000 | ((off >> 2) & 0x03FFFFFF)


def enc_bl(pc: int, target: int) -> int:
    off = target - pc
    assert off % 4 == 0 and -(1 << 27) <= off < (1 << 27)
    return 0x94000000 | ((off >> 2) & 0x03FFFFFF)


def enc_cbz_w(pc: int, target: int, rt: int) -> int:
    off = target - pc
    assert off % 4 == 0 and -(1 << 20) <= off < (1 << 20)
    return 0x34000000 | (((off >> 2) & 0x7FFFF) << 5) | (rt & 0x1F)


def enc_cbz_x(pc: int, target: int, rt: int) -> int:
    off = target - pc
    assert off % 4 == 0 and -(1 << 20) <= off < (1 << 20)
    return 0xB4000000 | (((off >> 2) & 0x7FFFF) << 5) | (rt & 0x1F)


def build_cave_insns() -> list[int]:
    loop_addr = CAVE_ADDR + 12 * 4    # 0x2d7b0
    unlock_addr = CAVE_ADDR + 24 * 4  # 0x2d7e0

    insns = [
        0x790E3A7F,                                    # 2d780: strh wzr, [x19, #1820]
        0xB948AA68,                                    # 2d784: ldr  w8, [x19, #2216]
        enc_cbz_w(CAVE_ADDR + 0x08, HOOK_RET_ADDR, 8), # 2d788: cbz  w8, 0xdb54
        0xD10103FF,                                    # 2d78c: sub  sp, sp, #0x40
        0xA9037BFD,                                    # 2d790: stp  x29, x30, [sp, #0x30]
        0xA90257F4,                                    # 2d794: stp  x20, x21, [sp, #0x20]
        0x9100C3FD,                                    # 2d798: add  x29, sp, #0x30
        0xA900FFFF,                                    # 2d79c: stp  xzr, xzr, [sp, #0x08]
        0x910023E0,                                    # 2d7a0: add  x0, sp, #0x08
        0x91204261,                                    # 2d7a4: add  x1, x19, #0x810
        enc_bl(CAVE_ADDR + 0x28, AUTOLOCK_CTOR_PLT),   # 2d7a8: bl   AutoLock::AutoLock
        0x91202275,                                    # 2d7ac: add  x21, x19, #0x808
        # loop (2d7b0):
        0xF94056A1,                                    # 2d7b0: ldr  x1, [x21, #168] (mHead)
        enc_cbz_x(CAVE_ADDR + 0x34, unlock_addr, 1),   # 2d7b4: cbz  x1, unlock
        0xF9400434,                                    # 2d7b8: ldr  x20, [x1, #8] (node->data)
        0xF94002A8,                                    # 2d7bc: ldr  x8, [x21] (vtable)
        0xAA1503E0,                                    # 2d7c0: mov  x0, x21
        0xF9400908,                                    # 2d7c4: ldr  x8, [x8, #16] (erase)
        0xD63F0100,                                    # 2d7c8: blr  x8
        enc_cbz_x(CAVE_ADDR + 0x4C, loop_addr, 20),    # 2d7cc: cbz  x20, loop
        0xAA1403E0,                                    # 2d7d0: mov  x0, x20
        0x2A1F03E1,                                    # 2d7d4: mov  w1, wzr
        enc_bl(CAVE_ADDR + 0x58, PAL_MEMFREE_EX_PLT),  # 2d7d8: bl   PAL_MemFreeEx
        enc_b(CAVE_ADDR + 0x5C, loop_addr),            # 2d7dc: b    loop
        # unlock (2d7e0):
        0x910023E0,                                    # 2d7e0: add  x0, sp, #0x08
        enc_bl(CAVE_ADDR + 0x64, AUTOLOCK_DTOR_PLT),   # 2d7e4: bl   AutoLock::~AutoLock
        0xA94257F4,                                    # 2d7e8: ldp  x20, x21, [sp, #0x20]
        0xA9437BFD,                                    # 2d7ec: ldp  x29, x30, [sp, #0x30]
        0x910103FF,                                    # 2d7f0: add  sp, sp, #0x40
        enc_b(CAVE_ADDR + 0x74, HOOK_RET_ADDR),        # 2d7f4: b    0xdb54
    ]
    assert CAVE_ADDR + len(insns) * 4 <= 0x2E000
    return insns


def pack_insns(insns: list[int]) -> bytes:
    return b"".join(struct.pack("<I", x) for x in insns)


def patch_rawconv_bytes(raw: bytes) -> tuple[bytes, dict]:
    orig_sha = hashlib.sha256(raw).hexdigest()
    assert orig_sha == EXPECTED_ORIG_SHA256, f"Input SHA256 mismatch: {orig_sha}"
    assert len(raw) == EXPECTED_SIZE, f"Input size mismatch: {len(raw)}"

    actual_hook = struct.unpack_from("<I", raw, HOOK_ADDR)[0]
    assert actual_hook == HOOK_ORIG_INSN, f"Unexpected hook insn: 0x{actual_hook:08x}"

    cave_bytes = pack_insns(build_cave_insns())
    assert all(b == 0 for b in raw[CAVE_ADDR : CAVE_ADDR + len(cave_bytes)]), "Code cave is not zero!"

    patched = bytearray(raw)
    struct.pack_into("<I", patched, HOOK_ADDR, enc_b(HOOK_ADDR, CAVE_ADDR))
    patched[CAVE_ADDR : CAVE_ADDR + len(cave_bytes)] = cave_bytes
    patched_bytes = bytes(patched)
    assert len(patched_bytes) == EXPECTED_SIZE

    diffs = [i for i in range(len(raw)) if raw[i] != patched_bytes[i]]
    hook_diffs = [i for i in diffs if HOOK_ADDR <= i < HOOK_ADDR + 4]
    cave_diffs = [i for i in diffs if CAVE_ADDR <= i < CAVE_ADDR + len(cave_bytes)]
    other_diffs = [i for i in diffs if i not in hook_diffs and i not in cave_diffs]
    assert not other_diffs, f"Unexpected diff outside hook/cave: {[hex(x) for x in other_diffs[:10]]}"
    assert len(diffs) == EXPECTED_DIFF_BYTES, f"Expected {EXPECTED_DIFF_BYTES} bytes diff, got {len(diffs)}"

    new_sha = hashlib.sha256(patched_bytes).hexdigest()
    assert new_sha == EXPECTED_PATCHED_SHA256, f"Output SHA256 mismatch: {new_sha}"

    return patched_bytes, {
        "orig_sha": orig_sha,
        "new_sha": new_sha,
        "hook_diff": len(hook_diffs),
        "cave_slot": len(cave_bytes),
        "cave_diff": len(cave_diffs),
        "total_diff": len(diffs),
        "other_diff": len(other_diffs),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Apply Step 4B RawConv::doStop() UAF fix to Sony pdx206 libexcal_raw_conv_plugin.so"
    )
    parser.add_argument(
        "--input",
        type=pathlib.Path,
        default=pathlib.Path("orig/libexcal_raw_conv_plugin.so"),
        help="Path to stock libexcal_raw_conv_plugin.so (default: orig/libexcal_raw_conv_plugin.so)",
    )
    parser.add_argument(
        "--output",
        type=pathlib.Path,
        default=pathlib.Path("build/libexcal_raw_conv_plugin_step4b.so"),
        help="Output path for patched libexcal_raw_conv_plugin.so (default: build/libexcal_raw_conv_plugin_step4b.so)",
    )
    args = parser.parse_args()

    raw = args.input.read_bytes()
    patched_bytes, stats = patch_rawconv_bytes(raw)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(patched_bytes)

    print(f"Input  SO  : {args.input}")
    print(f"Input  SHA : {stats['orig_sha']}")
    print(f"Output SO  : {args.output}")
    print(f"Output SHA : {stats['new_sha']}")
    print(f"File size  : {len(patched_bytes)} bytes")
    print(f"Hook patch : 0x{HOOK_ADDR:x}..0x{HOOK_ADDR+3:x} ({stats['hook_diff']} bytes changed)")
    print(
        f"Cave patch : 0x{CAVE_ADDR:x}..0x{CAVE_ADDR+stats['cave_slot']-1:x} "
        f"({stats['cave_slot']} bytes slot / {stats['cave_diff']} bytes changed)"
    )
    print(f"Total diff : {stats['total_diff']} bytes")
    print(f"Other diff : {stats['other_diff']} bytes")


if __name__ == "__main__":
    main()
