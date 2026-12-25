# Xperia 5 II (`pdx206`) GCam HAL & RAW Fix

**Author / 作者**: Hyoko & Gemini  
**Target / 适用环境**: Sony Xperia 5 II (`pdx206` / `XQ-AS72`), Custom AOSP / LineageOS-based ROMs (Magisk / KernelSU)

## 中文简介
通过无损 Overlay 挂载最小化修补 Sony 相机 HAL，零物理分区修改，禁用模块重启即可一键回滚：
- **修复点击对焦与 HDR+ 增强闪退**：原位自愈非法 `controlMode=255`、不支持的 `oisDataMode` 与无 OIS 镜头防抖参数，完整保留主摄/长焦硬件 OIS。
- **修复主摄强光/太阳不出片与长曝越界**：解锁主摄 `IMX557` 原生 `0.02ms (1/50,000s)` 高速电子快门下限，并对手动曝光/帧时长/ISO 做硬件边界钳位。
- **修复切 0.7x 超广角偶发崩溃与咔哒声**：修复 `libexcal_raw_conv_plugin.so` 中 `RawConv::doStop()` 漏清链表导致的跨会话 UAF。
- **解锁前置原生 RAW16**：开启前置 `S5K4H7` 传感器出厂预置的 `3264×2448` Bayer RAW16 与手动传感器能力，支持前置 HDR+ 增强。

## English Summary
Minimal KernelSU / Magisk vendor overlay for Google Camera on Sony Xperia 5 II (`pdx206`). Zero `/vendor` partition modification; disable module and reboot to roll back:
- **Fixes Tap-to-Focus & HDR+ Enhanced crashes**: Self-heals invalid `controlMode=255`, unsupported `oisDataMode`, and OIS requests on non-OIS lenses while keeping hardware OIS active on main/tele lenses.
- **Fixes Main-Cam strong-light / sun shot failure**: Unlocks `IMX557` native `0.02ms (1/50,000s)` fast electronic shutter floor and clamps manual exposure/frame-duration/ISO to hardware bounds.
- **Fixes 0.7x Ultra-Wide switch crash & OIS click**: Clears stale `mRawConvInfoList` nodes under mutex in `RawConv::doStop()` to eliminate cross-session UAF `SIGSEGV`.
- **Unlocks Front Native RAW16**: Enables factory-calibrated `3264×2448` Bayer RAW16 and `MANUAL_SENSOR` on front camera (`ID 1`) for front HDR+ Enhanced.
