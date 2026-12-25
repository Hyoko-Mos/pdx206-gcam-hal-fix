#!/usr/bin/env python3
"""
Step 1 + Step 2 + Step 3 + Step 5 in-place ARM64 patch for Sony libsomc_camerahal.so (pdx206).

- Step 1 (0x65b98..0x65bef, 88 bytes slot / 83 bytes diff):
    camera_device.cpp(7787) self-heal controlMode == 255 (0xff) -> 2 (USE_SCENE_MODE)
    when sceneMode == 1 (FACE_PRIORITY), else 1 (AUTO).
    Leaves 0x65bf0..0x65bfc untouched (shared tail-merged exit used by 49 branches).

- Step 2 (0x69718..0x6972b, 20 bytes / 5 instructions):
    camera_device.cpp(8986) self-heal unsupported statistics.oisDataMode -> 0 (OFF)
    via setStatisticsOisDataMode(x19, 0) and continue at 0x697d4.

- Step 3 (0x67ee8..0x67efb, 20 bytes / 5 instructions):
    camera_device.cpp(8578) self-heal unsupported lens.opticalStabilizationMode -> 0 (OFF)
    via setLensOpticalStabilizationMode(x19, 0) and continue at 0x67f44.
    Cameras supporting OIS [0, 1] never enter this branch.

- Step 5 (Plan A - manual sensor parameter clamping inside isHwLevelFull() gate):
    * Site A (0x69dc4..0x69deb, 40 bytes / 10 instructions):
        camera_device.cpp(9122) clamp SENSOR_EXPOSURE_TIME (int64_t) to [min, max],
        update [x25, #1296], call setSensorExposureTime(x19, clamped) @ 0x815e8,
        and continue at 0x69e8c.
        Leaves 0x69e20..0x69e30 untouched (shared tail-merged exit used by
        0x69f94, 0x6c3e4, and 0x6dbb8).
    * Site B (0x69f38..0x69f4f, 24 bytes / 6 instructions):
        camera_device.cpp(9150) clamp SENSOR_FRAME_DURATION (int64_t) to <= maxFrameDuration,
        update [sp, #0x70], call setSensorFrameDuration(x19, clamped) @ 0x816dc,
        and continue at 0x69ff0.
        Note: original check at 0x69f30..0x69f34 only rejects val > maxFrameDuration.
    * Site C (0x6a0a8..0x6a0cf, 40 bytes / 10 instructions):
        camera_device.cpp(9178) clamp SENSOR_SENSITIVITY (int32_t) to [min, max],
        update [x29, #-176], call setSensorSensitivity(x19, clamped) @ 0x817d8,
        and continue at 0x6a10c.
"""

import argparse
import hashlib
import pathlib
import struct

EXPECTED_ORIG_SHA256 = "72ea4bb24659f3fa6cdb64cda7f7225ee7eee46b0b816f1e18f3274e83ac6573"
EXPECTED_PATCHED_SHA256 = "75658db11d4447673ed19dd99cbd95121da2b429a078b4f6909cfb6b21bc5ff5"
EXPECTED_SIZE = 1051881
EXPECTED_DIFF_BYTES = 226

# Step 1 slot: 0x65b98..0x65bf0
STEP1_START = 0x65B98
STEP1_END = 0x65BF0
STEP1_ORIG_INSNS = [
    0xB0FFFE73,  # 65b98: adrp x19, 32000
    0x91149273,  # 65b9c: add  x19, x19, #0x524
    0x528005E1,  # 65ba0: mov  w1, #0x2f
    0x528007C2,  # 65ba4: mov  w2, #0x3e
    0xAA1303E0,  # 65ba8: mov  x0, x19
    0x9401A421,  # 65bac: bl   cec30 <__strrchr_chk@plt>
    0xB40000E0,  # 65bb0: cbz  x0, 65bcc
    0xB0FFFE60,  # 65bb4: adrp x0, 32000
    0x91149000,  # 65bb8: add  x0, x0, #0x524
    0x528005E1,  # 65bbc: mov  w1, #0x2f
    0x528007C2,  # 65bc0: mov  w2, #0x3e
    0x9401A41B,  # 65bc4: bl   cec30 <__strrchr_chk@plt>
    0x91000413,  # 65bc8: add  x19, x0, #0x1
    0xB9406BE6,  # 65bcc: ldr  w6, [sp, #104]
    0xB0FFFE61,  # 65bd0: adrp x1, 32000
    0xD0FFFEA2,  # 65bd4: adrp x2, 3b000
    0xF0FFFEC5,  # 65bd8: adrp x5, 40000
    0x9112AC21,  # 65bdc: add  x1, x1, #0x4ab
    0x913E4042,  # 65be0: add  x2, x2, #0xf90
    0x9104ECA5,  # 65be4: add  x5, x5, #0x13b
    0x528000C0,  # 65be8: mov  w0, #0x6
    0x5283CD64,  # 65bec: mov  w4, #0x1e6b
]

# Step 2 slot: 0x69718..0x6972c (5 instructions = 20 bytes)
STEP2_START = 0x69718
STEP2_END = 0x6972C
STEP2_ORIG_INSNS = [
    0xB0FFFE53,  # 69718: adrp x19, 32000
    0x91149273,  # 6971c: add  x19, x19, #0x524
    0x528005E1,  # 69720: mov  w1, #0x2f
    0x528007C2,  # 69724: mov  w2, #0x3e
    0xAA1303E0,  # 69728: mov  x0, x19
]

# Step 3 slot: 0x67ee8..0x67efc (5 instructions = 20 bytes)
STEP3_START = 0x67EE8
STEP3_END = 0x67EFC
STEP3_ORIG_INSNS = [
    0xF0FFFE53,  # 67ee8: adrp x19, 32000
    0x91149273,  # 67eec: add  x19, x19, #0x524
    0x528005E1,  # 67ef0: mov  w1, #0x2f
    0x528007C2,  # 67ef4: mov  w2, #0x3e
    0xAA1303E0,  # 67ef8: mov  x0, x19
]

# Step 5 Site A slot: 0x69dc4..0x69dec (10 instructions = 40 bytes)
# Preserves shared tail-merged exit at 0x69e20..0x69e30.
STEP5A_START = 0x69DC4
STEP5A_END = 0x69DEC
STEP5A_ORIG_INSNS = [
    0xB0FFFE53,  # 69dc4: adrp x19, 32000
    0x91149273,  # 69dc8: add  x19, x19, #0x524
    0x528005E1,  # 69dcc: mov  w1, #0x2f
    0x528007C2,  # 69dd0: mov  w2, #0x3e
    0xAA1303E0,  # 69dd4: mov  x0, x19
    0x94019396,  # 69dd8: bl   cec30 <__strrchr_chk@plt>
    0xB40000E0,  # 69ddc: cbz  x0, 69df8
    0xB0FFFE40,  # 69de0: adrp x0, 32000
    0x91149000,  # 69de4: add  x0, x0, #0x524
    0x528005E1,  # 69de8: mov  w1, #0x2f
]

# Step 5 Site B slot: 0x69f38..0x69f50 (6 instructions = 24 bytes)
STEP5B_START = 0x69F38
STEP5B_END = 0x69F50
STEP5B_ORIG_INSNS = [
    0xB0FFFE53,  # 69f38: adrp x19, 32000
    0x91149273,  # 69f3c: add  x19, x19, #0x524
    0x528005E1,  # 69f40: mov  w1, #0x2f
    0x528007C2,  # 69f44: mov  w2, #0x3e
    0xAA1303E0,  # 69f48: mov  x0, x19
    0x94019339,  # 69f4c: bl   cec30 <__strrchr_chk@plt>
]

# Step 5 Site C slot: 0x6a0a8..0x6a0d0 (10 instructions = 40 bytes)
STEP5C_START = 0x6A0A8
STEP5C_END = 0x6A0D0
STEP5C_ORIG_INSNS = [
    0x90FFFE53,  # 6a0a8: adrp x19, 32000
    0x91149273,  # 6a0ac: add  x19, x19, #0x524
    0x528005E1,  # 6a0b0: mov  w1, #0x2f
    0x528007C2,  # 6a0b4: mov  w2, #0x3e
    0xAA1303E0,  # 6a0b8: mov  x0, x19
    0x940192DD,  # 6a0bc: bl   cec30 <__strrchr_chk@plt>
    0xB40000E0,  # 6a0c0: cbz  x0, 6a0dc
    0x90FFFE40,  # 6a0c4: adrp x0, 32000
    0x91149000,  # 6a0c8: add  x0, x0, #0x524
    0x528005E1,  # 6a0cc: mov  w1, #0x2f
]


def enc_b(pc: int, target: int) -> int:
    off = target - pc
    assert off % 4 == 0 and -(1 << 27) <= off < (1 << 27)
    return 0x14000000 | ((off >> 2) & 0x03FFFFFF)


def enc_bl(pc: int, target: int) -> int:
    off = target - pc
    assert off % 4 == 0 and -(1 << 27) <= off < (1 << 27)
    return 0x94000000 | ((off >> 2) & 0x03FFFFFF)


def enc_b_cond(pc: int, target: int, cond: int) -> int:
    off = target - pc
    assert off % 4 == 0 and -(1 << 20) <= off < (1 << 20)
    return 0x54000000 | (((off >> 2) & 0x7FFFF) << 5) | (cond & 0xF)


def enc_cbnz_w(pc: int, target: int, rt: int) -> int:
    off = target - pc
    assert off % 4 == 0 and -(1 << 20) <= off < (1 << 20)
    return 0x35000000 | (((off >> 2) & 0x7FFFF) << 5) | (rt & 0x1F)


def pack_insns(insns: list[int]) -> bytes:
    return b"".join(struct.pack("<I", x) for x in insns)


def build_step1_insns() -> list[int]:
    return [
        0xB9406BE9,                        # 65b98: ldr  w9, [sp, #0x68]
        0x7103FD3F,                        # 65b9c: cmp  w9, #0xff
        enc_b_cond(0x65BA0, 0x65BD8, 0x1), # 65ba0: b.ne 65bd8 (fail)
        0x9101C3E1,                        # 65ba4: add  x1, sp, #0x70
        0xAA1303E0,                        # 65ba8: mov  x0, x19
        0xB90073FF,                        # 65bac: str  wzr, [sp, #0x70]
        enc_bl(0x65BB0, 0xD0080),          # 65bb0: bl   getControlSceneMode@plt
        0x52800021,                        # 65bb4: mov  w1, #1 (AUTO)
        enc_cbnz_w(0x65BB8, 0x65BC8, 0),   # 65bb8: cbnz w0, 65bc8 (apply)
        0xB94073E9,                        # 65bbc: ldr  w9, [sp, #0x70]
        0x7100053F,                        # 65bc0: cmp  w9, #1 (FACE_PRIORITY)
        0x1A811421,                        # 65bc4: cinc w1, w1, eq
        0xB9006BE1,                        # 65bc8: str  w1, [sp, #0x68]
        0xAA1303E0,                        # 65bcc: mov  x0, x19
        enc_bl(0x65BD0, 0x7762C),          # 65bd0: bl   setControlMode
        enc_b(0x65BD4, 0x65DAC),           # 65bd4: b    65dac (continue)
        0x128002B6,                        # 65bd8: mov  w22, #-22
        enc_b(0x65BDC, 0x65D18),           # 65bdc: b    65d18 (failed exit)
        0xD503201F,                        # 65be0: nop
        0xD503201F,                        # 65be4: nop
        0xD503201F,                        # 65be8: nop
        0xD503201F,                        # 65bec: nop
    ]


def build_step2_insns() -> list[int]:
    return [
        0xB81503BF,                        # 69718: stur wzr, [x29, #-176]
        0x2A1F03E1,                        # 6971c: mov  w1, wzr (OFF = 0)
        0xAA1303E0,                        # 69720: mov  x0, x19
        enc_bl(0x69724, 0x88A7C),          # 69724: bl   setStatisticsOisDataMode
        enc_b(0x69728, 0x697D4),           # 69728: b    697d4 (continue)
    ]


def build_step3_insns() -> list[int]:
    return [
        0xB81503BF,                        # 67ee8: stur wzr, [x29, #-176]
        0x2A1F03E1,                        # 67eec: mov  w1, wzr (OFF = 0)
        0xAA1303E0,                        # 67ef0: mov  x0, x19
        enc_bl(0x67EF4, 0x7C9B4),          # 67ef4: bl   setLensOpticalStabilizationMode
        enc_b(0x67EF8, 0x67F44),           # 67ef8: b    67f44 (continue)
    ]


def build_step5a_insns() -> list[int]:
    # SENSOR_EXPOSURE_TIME (int64_t): clamp x8 to [min, max] at [sp, #0x70] / [sp, #0x78]
    return [
        0xF9403BE9,                        # 69dc4: ldr  x9, [sp, #0x70]      (min)
        0xF9403FEA,                        # 69dc8: ldr  x10, [sp, #0x78]     (max)
        0xEB09011F,                        # 69dcc: cmp  x8, x9
        0x9A88B121,                        # 69dd0: csel x1, x9, x8, lt       (val < min ? min : val)
        0xEB0A003F,                        # 69dd4: cmp  x1, x10
        0x9A81C141,                        # 69dd8: csel x1, x10, x1, gt      (x1 > max ? max : x1)
        0xF9028B21,                        # 69ddc: str  x1, [x25, #1296]     (sync local var)
        0xAA1303E0,                        # 69de0: mov  x0, x19              (this)
        enc_bl(0x69DE4, 0x815E8),          # 69de4: bl   setSensorExposureTime(long)
        enc_b(0x69DE8, 0x69E8C),           # 69de8: b    69e8c (continue)
    ]


def build_step5b_insns() -> list[int]:
    # SENSOR_FRAME_DURATION (int64_t): clamp x8 to <= x9 (maxFrameDuration)
    return [
        0xEB09011F,                        # 69f38: cmp  x8, x9
        0x9A88C121,                        # 69f3c: csel x1, x9, x8, gt       (val > max ? max : val)
        0xF9003BE1,                        # 69f40: str  x1, [sp, #0x70]      (sync local var)
        0xAA1303E0,                        # 69f44: mov  x0, x19              (this)
        enc_bl(0x69F48, 0x816DC),          # 69f48: bl   setSensorFrameDuration(long)
        enc_b(0x69F4C, 0x69FF0),           # 69f4c: b    69ff0 (continue)
    ]


def build_step5c_insns() -> list[int]:
    # SENSOR_SENSITIVITY (int32_t): clamp w8 to [min, max] at [sp, #0x70] / [sp, #0x74]
    return [
        0xB94073E9,                        # 6a0a8: ldr  w9, [sp, #0x70]      (min)
        0xB94077EA,                        # 6a0ac: ldr  w10, [sp, #0x74]     (max)
        0x6B09011F,                        # 6a0b0: cmp  w8, w9
        0x1A88B121,                        # 6a0b4: csel w1, w9, w8, lt       (val < min ? min : val)
        0x6B0A003F,                        # 6a0b8: cmp  w1, w10
        0x1A81C141,                        # 6a0bc: csel w1, w10, w1, gt      (w1 > max ? max : w1)
        0xB81503A1,                        # 6a0c0: stur w1, [x29, #-176]     (sync local var)
        0xAA1303E0,                        # 6a0c4: mov  x0, x19              (this)
        enc_bl(0x6A0C8, 0x817D8),          # 6a0c8: bl   setSensorSensitivity(int)
        enc_b(0x6A0CC, 0x6A10C),           # 6a0cc: b    6a10c (continue)
    ]


PATCH_SITES = [
    ("Step1 ", STEP1_START, STEP1_END, STEP1_ORIG_INSNS, build_step1_insns),
    ("Step2 ", STEP2_START, STEP2_END, STEP2_ORIG_INSNS, build_step2_insns),
    ("Step3 ", STEP3_START, STEP3_END, STEP3_ORIG_INSNS, build_step3_insns),
    ("Step5A", STEP5A_START, STEP5A_END, STEP5A_ORIG_INSNS, build_step5a_insns),
    ("Step5B", STEP5B_START, STEP5B_END, STEP5B_ORIG_INSNS, build_step5b_insns),
    ("Step5C", STEP5C_START, STEP5C_END, STEP5C_ORIG_INSNS, build_step5c_insns),
]


def patch_hal_bytes(raw: bytes) -> tuple[bytes, dict]:
    orig_sha = hashlib.sha256(raw).hexdigest()
    assert orig_sha == EXPECTED_ORIG_SHA256, f"Input SHA256 mismatch: {orig_sha}"
    assert len(raw) == EXPECTED_SIZE, f"Input size mismatch: {len(raw)}"

    patched = bytearray(raw)
    for name, start, end, orig_insns, builder in PATCH_SITES:
        orig_bytes = pack_insns(orig_insns)
        assert len(orig_bytes) == end - start, f"{name} orig len mismatch"
        assert raw[start:end] == orig_bytes, f"{name} original bytes mismatch at 0x{start:x}"
        new_bytes = pack_insns(builder())
        assert len(new_bytes) == end - start, f"{name} new len mismatch"
        patched[start:end] = new_bytes

    patched_bytes = bytes(patched)
    assert len(patched_bytes) == EXPECTED_SIZE

    diffs = [i for i in range(len(raw)) if raw[i] != patched_bytes[i]]
    covered = set()
    site_stats = []
    for name, start, end, _, _ in PATCH_SITES:
        site_diffs = [i for i in diffs if start <= i < end]
        assert site_diffs, f"{name} produced no diff"
        covered.update(site_diffs)
        site_stats.append((name, min(site_diffs), max(site_diffs), len(site_diffs)))

    other_diffs = [i for i in diffs if i not in covered]
    assert not other_diffs, f"Unexpected diff outside patch sites: {[hex(x) for x in other_diffs[:10]]}"
    assert len(diffs) == EXPECTED_DIFF_BYTES, f"Expected {EXPECTED_DIFF_BYTES} bytes diff, got {len(diffs)}"

    new_sha = hashlib.sha256(patched_bytes).hexdigest()
    assert new_sha == EXPECTED_PATCHED_SHA256, f"Output SHA256 mismatch: {new_sha}"

    return patched_bytes, {
        "orig_sha": orig_sha,
        "new_sha": new_sha,
        "site_stats": site_stats,
        "total_diff": len(diffs),
        "other_diff": len(other_diffs),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Apply Step 1/2/3/5 ARM64 patches to Sony pdx206 libsomc_camerahal.so"
    )
    parser.add_argument(
        "--input",
        type=pathlib.Path,
        default=pathlib.Path("orig/libsomc_camerahal.so"),
        help="Path to stock libsomc_camerahal.so (default: orig/libsomc_camerahal.so)",
    )
    parser.add_argument(
        "--output",
        type=pathlib.Path,
        default=pathlib.Path("build/libsomc_camerahal_step5.so"),
        help="Output path for patched libsomc_camerahal.so (default: build/libsomc_camerahal_step5.so)",
    )
    args = parser.parse_args()

    raw = args.input.read_bytes()
    patched_bytes, stats = patch_hal_bytes(raw)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(patched_bytes)

    for name, s_min, s_max, count in stats["site_stats"]:
        print(f"{name} diff : 0x{s_min:x}..0x{s_max:x} ({count} bytes changed)")
    print(f"Input  SO  : {args.input}")
    print(f"Input  SHA : {stats['orig_sha']}")
    print(f"Output SO  : {args.output}")
    print(f"Output SHA : {stats['new_sha']}")
    print(f"File size  : {len(patched_bytes)} bytes")
    print(f"Total diff : {stats['total_diff']} bytes")
    print(f"Other diff : {stats['other_diff']} bytes")


if __name__ == "__main__":
    main()
