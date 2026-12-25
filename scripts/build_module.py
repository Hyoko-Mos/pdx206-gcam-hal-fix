#!/usr/bin/env python3
"""
Build the complete KernelSU / Magisk module zip (pdx206-camhal-fix-v0.5.2.zip)
from stock Sony Xperia 5 II (pdx206) vendor camera binaries.

Stock binaries are never redistributed in this repository; extract them from your
own device via `adb pull` into `orig/` or pass custom paths via CLI flags.
"""

import argparse
import hashlib
import pathlib
import struct
import sys
import zipfile

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from patch_hal_step5 import EXPECTED_PATCHED_SHA256 as EXPECTED_STEP5_SO_SHA
from patch_hal_step5 import patch_hal_bytes
from patch_rawconv_step4b import EXPECTED_PATCHED_SHA256 as EXPECTED_PAT_RAWCONV_SHA
from patch_rawconv_step4b import patch_rawconv_bytes

EXPECTED_ORIG_DAT_SHA = "24b307b9efdab48d36be563245e80f36687262b17c4f9e0398ad00114b8e74a9"
EXPECTED_PAT_DAT_SHA = "5b727f7d5291b619d1e577c9d7d4e2f0400283dec600bea9a5f8f5d2b0a6724b"

MODULE_ZIP_NAME = "pdx206-camhal-fix-v0.5.2.zip"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_text_file(name: str, data: bytes) -> None:
    assert b"\r" not in data, f"{name} must use LF line endings!"
    assert not data.startswith(b"\xef\xbb\xbf"), f"{name} must not have UTF-8 BOM!"


def build_supported_dat(orig_dat: bytes) -> bytes:
    assert len(orig_dat) == 123340, f"Unexpected supported.dat size: {len(orig_dat)}"
    assert sha256_bytes(orig_dat) == EXPECTED_ORIG_DAT_SHA, "Original supported.dat SHA256 mismatch!"

    buf = bytearray(orig_dat)
    cam1 = 0x1C + 1 * 0x502C  # 0x5048

    assert buf[cam1 + 0x0007] == 0x00
    buf[cam1 + 0x0007] = 0x01

    assert struct.unpack_from("<I", buf, cam1 + 0x18BC)[0] == 32
    struct.pack_into("<I", buf, cam1 + 0x18BC, 33)

    slot = cam1 + 0x2040
    assert all(b == 0 for b in buf[slot : slot + 60]), "Camera 1 stream slot 32 not empty!"
    entry = bytearray(60)
    struct.pack_into("<IIIff", entry, 0x00, 0x04000000, 3264, 2448, 33.333332, 33.333332)
    struct.pack_into("<f", entry, 0x1C, 100.0)
    buf[slot : slot + 60] = entry

    assert buf[cam1 + 0x38E9] == 0x00
    buf[cam1 + 0x38E9] = 0x01

    # Unlock Camera 0 (0x0001C) & Camera 2 (0x0A074) min exposure time floor to 20,000 ns (0.02 ms / 1/50,000 s)
    for cam_idx, expected_base in ((0, 0x0001C), (2, 0x0A074)):
        cam = 0x1C + cam_idx * 0x502C
        assert cam == expected_base, f"Unexpected base for cam {cam_idx}: {hex(cam)}"
        # SonyTagSensorInfoExposureTimeRange min: LE uint32 100000 -> 20000 ns
        assert struct.unpack_from("<I", buf, cam + 0x36FC)[0] == 100000, (
            f"Unexpected cam {cam_idx} +0x36FC value"
        )
        struct.pack_into("<I", buf, cam + 0x36FC, 20000)
        # ANDROID_SENSOR_INFO_EXPOSURE_TIME_RANGE (0xf0003) min: LE float32 0.1f (0x3DCCCCCD) -> 0.02f (0x3CA3D70A)
        assert struct.unpack_from("<I", buf, cam + 0x3718)[0] == 0x3DCCCCCD, (
            f"Unexpected cam {cam_idx} +0x3718 value"
        )
        struct.pack_into("<I", buf, cam + 0x3718, 0x3CA3D70A)

    out = bytes(buf)
    diffs = [i for i in range(len(orig_dat)) if orig_dat[i] != out[i]]
    assert len(diffs) == 32, f"Expected 32 bytes diff, got {len(diffs)}"
    assert sha256_bytes(out) == EXPECTED_PAT_DAT_SHA, f"Unexpected patched dat sha: {sha256_bytes(out)}"
    return out


def add_exec_file(zf: zipfile.ZipFile, name: str, data: bytes) -> None:
    info = zipfile.ZipInfo(name)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100755 << 16
    zf.writestr(info, data)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build reproducible pdx206-camhal-fix-v0.5.2.zip from stock vendor files"
    )
    parser.add_argument(
        "--orig-hal",
        type=pathlib.Path,
        default=pathlib.Path("orig/libsomc_camerahal.so"),
        help="Path to stock libsomc_camerahal.so (default: orig/libsomc_camerahal.so)",
    )
    parser.add_argument(
        "--orig-dat",
        type=pathlib.Path,
        default=pathlib.Path("orig/supported.dat"),
        help="Path to stock supported.dat (default: orig/supported.dat)",
    )
    parser.add_argument(
        "--orig-rawconv",
        type=pathlib.Path,
        default=pathlib.Path("orig/libexcal_raw_conv_plugin.so"),
        help="Path to stock libexcal_raw_conv_plugin.so (default: orig/libexcal_raw_conv_plugin.so)",
    )
    parser.add_argument(
        "--out-dir",
        type=pathlib.Path,
        default=pathlib.Path("build"),
        help="Output directory for patched binaries and module zip (default: build)",
    )
    args = parser.parse_args()

    out_dir: pathlib.Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    step5_so, _ = patch_hal_bytes(args.orig_hal.read_bytes())
    assert sha256_bytes(step5_so) == EXPECTED_STEP5_SO_SHA

    pat_dat = build_supported_dat(args.orig_dat.read_bytes())
    assert sha256_bytes(pat_dat) == EXPECTED_PAT_DAT_SHA

    pat_rc, _ = patch_rawconv_bytes(args.orig_rawconv.read_bytes())
    assert sha256_bytes(pat_rc) == EXPECTED_PAT_RAWCONV_SHA

    module_prop_bytes = (REPO_ROOT / "module" / "module.prop").read_bytes()
    readme_bytes = (REPO_ROOT / "module" / "README.md").read_bytes()
    skip_mount_bytes = (REPO_ROOT / "module" / "skip_mount").read_bytes()
    post_fs_data_bytes = (REPO_ROOT / "module" / "post-fs-data.sh").read_bytes()
    service_sh_bytes = (REPO_ROOT / "module" / "service.sh").read_bytes()

    check_text_file("module.prop", module_prop_bytes)
    check_text_file("README.md", readme_bytes)
    check_text_file("post-fs-data.sh", post_fs_data_bytes)
    check_text_file("service.sh", service_sh_bytes)
    assert len(skip_mount_bytes) == 0, f"skip_mount must be 0 bytes, got {len(skip_mount_bytes)}"

    (out_dir / "libsomc_camerahal_step5.so").write_bytes(step5_so)
    (out_dir / "supported_v0.5.dat").write_bytes(pat_dat)
    (out_dir / "libexcal_raw_conv_plugin_step4b.so").write_bytes(pat_rc)

    entries = [
        ("module.prop", module_prop_bytes),
        ("README.md", readme_bytes),
        ("skip_mount", skip_mount_bytes),
        ("post-fs-data.sh", post_fs_data_bytes),
        ("service.sh", service_sh_bytes),
        ("files/vendor/lib64/libsomc_camerahal.so", step5_so),
        ("files/vendor/camera/supported.dat", pat_dat),
        ("files/vendor/lib64/camera/libexcal_raw_conv_plugin.so", pat_rc),
    ]

    out_zip = out_dir / MODULE_ZIP_NAME
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("module.prop", module_prop_bytes)
        zf.writestr("README.md", readme_bytes)
        zf.writestr("skip_mount", skip_mount_bytes)
        add_exec_file(zf, "post-fs-data.sh", post_fs_data_bytes)
        add_exec_file(zf, "service.sh", service_sh_bytes)
        zf.writestr("files/vendor/lib64/libsomc_camerahal.so", step5_so)
        zf.writestr("files/vendor/camera/supported.dat", pat_dat)
        zf.writestr("files/vendor/lib64/camera/libexcal_raw_conv_plugin.so", pat_rc)

    print(f"BUILT: {out_zip} ({out_zip.stat().st_size} bytes)")
    for name, data in entries:
        print(f"  {name:55s} ({len(data):7d} B) SHA256: {sha256_bytes(data)}")


if __name__ == "__main__":
    main()
