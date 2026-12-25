# Sony Xperia 5 II (`pdx206`) GCam HAL & RAW Fix

**Author / 作者**: Hyoko & Gemini  
**License**: MIT (scripts & documentation only; see Disclaimer below)

> 通过 Magisk / KernelSU 无损 Vendor Overlay 最小化修补 Sony 相机 HAL 与配置文件，零物理分区修改，禁用模块重启即可一键 100% 回滚。  
> Minimal Magisk / KernelSU vendor overlay that fixes Google Camera crashes on Sony Xperia 5 II (`pdx206`) Custom AOSP / LineageOS-based ROMs with zero `/vendor` partition modification. Disable and reboot to roll back.

---

## 修复总览 / Overview of Fixes

| Step | 问题 / Issue | 根因与方案 / Root Cause & Fix | 影响文件 / Target Binary |
| :--- | :--- | :--- | :--- |
| **Step 1** | 点击对焦闪退<br>Tap-to-Focus crash | `Lkte.g` 漏检 `CONTROL_MODE = -1`，截断为 `255` 被 HAL `L7787` 拒帧。原位自愈 `255 → 2 (USE_SCENE_MODE)` 或 `1 (AUTO)`，保留共用尾出口 `0x65bf0..0x65bfc`。<br>Self-heals invalid `controlMode=255` in `camera_device.cpp(7787)` without touching the shared tail-merged exit. | `libsomc_camerahal.so` (`0x65b98..0x65bef`) |
| **Step 2** | HDR+ 增强闪退<br>HDR+ Enhanced crash | `Lgiz.d` 硬编码 `STATISTICS_OIS_DATA_MODE = 1`，全 5 摄仅支持 `[0]`。在 `L8986` 原位改写为 `0 (OFF)`，零影响硬件 OIS 与多帧合成。<br>Self-heals unsupported `oisDataMode` to `0 (OFF)` at `camera_device.cpp(8986)`, keeping hardware OIS intact. | `libsomc_camerahal.so` (`0x69718..0x6972b`) |
| **Step 3** | 前置黑屏 & 无 OIS 镜头崩溃<br>Front camera black screen & non-OIS crash | 开启 `supported.dat` 中 `S5K4H7` 出厂预置的原生 `3264×2448` Bayer RAW16 与 `MANUAL_SENSOR` 能力，并在 HAL `L8578` 原位自愈无 OIS 镜头的 `opticalStabilizationMode` 为 `0 (OFF)`。<br>Enables factory-calibrated front `3264×2448` RAW16 & `MANUAL_SENSOR` in `supported.dat`, and self-heals OIS requests on non-OIS lenses at `camera_device.cpp(8578)`. | `supported.dat` (`Camera 1`) + `libsomc_camerahal.so` (`0x67ee8..0x67efb`) |
| **Step 4B** | 切 0.7x 超广角偶发崩溃与咔哒声<br>0.7x Ultra-Wide switch crash & OIS click | `RawConv::doStop()` 漏清 `mRawConvInfoList` 导致跨会话 UAF `SIGSEGV`。在代码洞 `0x2d780` 加锁安全摘除并释放残余节点（不解引用 `ImageBuf*`）。<br>Drains residual `mRawConvInfoList` nodes under `AutoLock` in `RawConv::doStop()` via code cave `0x2d780` to eliminate cross-session UAF. | `libexcal_raw_conv_plugin.so` (`0xdb50` + `0x2d780..0x2d7f7`) |
| **Step 5** | 主摄强光/太阳不出片 & 手动曝光越界<br>Main-cam strong-light shot failure & manual parameter clamp | 解锁主摄 `IMX557` 原生 `0.02 ms (1/50,000 s)` 超短电子快门下限（通过 `libgcam` `CheckRequestConsistency` 校验并保留 +1.32 EV 高光），并对 `L9122/L9150/L9178` 曝光、帧时长、ISO 做硬件边界钳位。<br>Unlocks `IMX557` native `0.02 ms (1/50,000 s)` shutter floor and clamps manual exposure/frame-duration/ISO to hardware bounds at `L9122/L9150/L9178`. | `supported.dat` (`Camera 0 & 2`) + `libsomc_camerahal.so` (`0x69dc4..0x6a0cf`) |

---

## 适用固件与环境 / Compatibility & Stock Checksums

- **设备 / Device**: Sony Xperia 5 II (`pdx206` / `XQ-AS72`, Snapdragon 865 / `sm8250`)
- **固件 / Firmware**: 使用 Sony Android 12 Vendor `58.2.A.10.126` 同源 HAL 二进制的类原生 / LineageOS 系 ROM（如 AviumUI 等）
- **Root 框架 / Root Manager**: Magisk / KernelSU 2.x/3.x / KernelSU Next / APatch（采用 `post-fs-data.sh` 极早挂载 + `skip_mount`，彻底避免 Linux 4.19 上 `meta-overlayfsx` 对 `/vendor` 子挂载报 `ENOSYS` 失败及开机竞态，零依赖开箱即用）

> [!IMPORTANT]
> 补丁脚本内置严格的 SHA256 校验。若你的 ROM 使用不同版本的 Sony Vendor 二进制，请先核对以下原厂哈希：

| 原厂文件 / Stock Path | 预期大小 / Size | 预期原厂 SHA256 / Expected Stock SHA256 | 补丁后 SHA256 / Patched SHA256 |
| :--- | :--- | :--- | :--- |
| `/vendor/lib64/libsomc_camerahal.so` | `1,051,881 B` | `72ea4bb24659f3fa6cdb64cda7f7225ee7eee46b0b816f1e18f3274e83ac6573` | `75658db11d4447673ed19dd99cbd95121da2b429a078b4f6909cfb6b21bc5ff5` |
| `/vendor/camera/supported.dat` | `123,340 B` | `24b307b9efdab48d36be563245e80f36687262b17c4f9e0398ad00114b8e74a9` | `5b727f7d5291b619d1e577c9d7d4e2f0400283dec600bea9a5f8f5d2b0a6724b` |
| `/vendor/lib64/camera/libexcal_raw_conv_plugin.so` | `200,056 B` | `22646811ed01be57057f910b0c03fdfcadb0c93c7550f02140465659ad55b637` | `d03dc88896bdbb592a22be5be0625f622af972a92632add3261b3900d3d52f1f` |

---

## 安装与一键回滚 / Installation & Rollback

### 安装 / Install
1. 从本仓库 **Releases** 下载 `pdx206-camhal-fix-v0.5.2.zip`（或按下方步骤自行复现构建）。
2. 在 **Magisk / KernelSU / KernelSU Next / APatch** 管理器中刷入模块并重启手机。
   - *Uses `skip_mount` + early `post-fs-data.sh` bind mount (with lightweight `service.sh` safety fallback): avoids `meta-overlayfsx` `ENOSYS` failures on Linux 4.19 `/vendor` sub-mounts and eliminates `boot_completed` `cameraserver` restart race conditions. Zero extra metamodule required.*

### 一键回滚 / Rollback
- 在 Magisk / KernelSU 管理器中禁用或移除 **`Xperia 5 II (pdx206) GCam HAL & RAW Fix`** 并重启，即可 100% 恢复原厂 `/vendor` 状态。

---

## AGC 8.8 推荐配置小贴士 / AGC 8.8 Tips

- **镜头列表 / Lens ID List**: 建议勾选镜头 `1, 2, 3, 4`（隐藏冗余逻辑多摄 `0`，避免切镜黑屏与无法从前摄切回后摄的问题）。
  - *Enable camera IDs `1, 2, 3, 4` and hide redundant logical camera `0`.*
- **可选：防止 `:crash_report` 弹窗 / Optional SilentFeedback Disable**:
  AGC 8.8 V8 单包化缺失 PairIP 子进程资产，当废片触发 `SilentFeedbackService` 时会导致 `:crash_report` 子进程崩溃弹窗。执行以下命令可彻底静默消除（不影响正常拍照与系统）：
  ```bash
  adb shell su -c "pm disable com.agc.gcam88/com.google.android.apps.camera.app.silentfeedback.SilentFeedbackService"
  ```
  如需恢复，将 `disable` 替换为 `enable` 即可。

---

## 自行复现构建 / Reproduce Build from Your Device

本仓库**不包含**任何 Sony 专有二进制文件。请从你自己的 `pdx206` 设备提取原厂文件后运行构建脚本（Python 3.10+，无第三方依赖）：

```bash
mkdir -p orig
adb pull /vendor/lib64/libsomc_camerahal.so orig/
adb pull /vendor/camera/supported.dat orig/
adb pull /vendor/lib64/camera/libexcal_raw_conv_plugin.so orig/

python3 -u scripts/build_module.py
# 输出 / Output: build/pdx206-camhal-fix-v0.5.2.zip
```

也可以单独运行单文件补丁脚本：

```bash
python3 -u scripts/patch_hal_step5.py --input orig/libsomc_camerahal.so --output build/libsomc_camerahal_step5.so
python3 -u scripts/patch_rawconv_step4b.py --input orig/libexcal_raw_conv_plugin.so --output build/libexcal_raw_conv_plugin_step4b.so
```

---

## 技术文档 / Documentation

- [完整适配路线、根因分析与验证记录 (`docs/FIX_RECORD.md`)](docs/FIX_RECORD.md)
- [`validateCaptureSettings` 全量校验与拒帧边界表 (`docs/validateCaptureSettings_report.md`)](docs/validateCaptureSettings_report.md)

---

## 免责声明与版权声明 / Disclaimer & Copyright

- 本仓库仅开源**纯 Python 补丁脚本、模块元数据与逆向技术文档**，采用 [MIT License](LICENSE) 发布。
- 本仓库**不包含且不分发**任何 Sony 专有二进制文件（`.so` / `.dat`）或 Google Camera APK。`libsomc_camerahal.so`、`supported.dat` 与 `libexcal_raw_conv_plugin.so` 的版权归 **Sony Corporation** 所有。
- 刷入与修改存在一定风险，请确保已了解 Magisk / KernelSU 安全模式或模块禁用方式。使用本工具即表示您自愿承担相关风险。
