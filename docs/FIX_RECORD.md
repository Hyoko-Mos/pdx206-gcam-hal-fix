# Sony Xperia 5 II (`pdx206`) Google Camera (AGC 8.8 V8) 适配技术路线、根因与修复记录

> 记录日期：2026-12-25 · 适用设备：Sony Xperia 5 II (`pdx206` / `XQ-AS72`, Snapdragon 865 / `sm8250`)  
> 目标应用：`AGC8.8.224_V8.0.apk`（包名 `com.agc.gcam88`，`versionName=8.8.224.514217832.10`）

---

## 一、设备环境与实机 Camera2 基线

### 1. 系统与 Root 环境
- **ROM**：AviumUI 16.2.1（Android 16 / SDK 36，LineageOS 23.0 基底，`ro.avium.status_fake_prop=1` 伪装为 Sony Android 12 指纹）
- **Root**：KernelSU Next (`ksud 3.2.0`)
- **关键 Vendor HAL 文件**：`/vendor/lib64/libsomc_camerahal.so`
  - 原始大小：`1,051,881` 字节
  - 原始 SHA256：`72ea4bb24659f3fa6cdb64cda7f7225ee7eee46b0b816f1e18f3274e83ac6573`
  - 所属服务：`vendor.somc.hardware.camera-provider-1-0`（`/vendor/bin/hw/vendor.somc.hardware.camera.provider@1.0-service`）

### 2. 实机 5 摄 Camera2 硬件能力摘要（来源：`dumpsys media.camera`）
| Camera ID | 角色 | Hardware Level | RAW | BURST | OIS (`availableOpticalStabilization`) | `availableOisDataModes` | `control.availableModes` | 备注 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **0** | 逻辑后摄 | `FULL` | 有 | 有 | `[0, 1]` | **`[0]`** | `[0, 1, 2, 3]` | `physicalIds=[2, 3]` |
| **1** | 前置 | `LIMITED` | **无** | 无 | `[0]` | **`[0]`** | `[0, 1, 2]` | AGC 首启扫描 RAW 抛非致命 NPE |
| **2** | 后置主摄 (1.0x) | `FULL` | 有 | 有 | `[0, 1]` | **`[0]`** | `[0, 1, 2, 3]` | ISO `[64, 3200]`，曝光 `[0.1ms, 1.0s]` |
| **3** | 长焦 (2.4x) | `LIMITED` | 有 | 无 | `[0, 1]` | **`[0]`** | `[0, 1, 2, 3]` | ISO `[25, 1000]`，曝光 `[0.1ms, 100ms]` |
| **4** | 超广角 (0.7x) | `LIMITED` | 有 | 无 | **`[0]`（无 OIS）** | **`[0]`** | `[0, 1, 2, 3]` | API1 直接映射 Device 2，ISO `[50, 1600]`，曝光 `<=100ms` |

---

## 二、技术路线演进与已证伪弯路

在最终落地方案前，我们通过实机与反编译排除了 3 条无效或撞墙的旧思路：

1. **❌ `vendor.camera.aux.packagelist` / `config_cameraAuxPackageAllowList` 解锁副摄（已证伪）**
   - 实机证据：未启用任何模块时 AGC 即能枚举 `2, 4, 3, 0` 并正常切换镜头；超广 ID 4 在 API1 原生映射为 Device 2；Sony HAL 二进制内不含任何 `packagelist`/`aux` 读取逻辑。
2. **❌ 仅靠修改 AGC `shared_prefs` 修复点击对焦与 HDR+ 增强（已证伪）**
   - 全包 4 个 DEX 逆向证实：`Lkte.g` 漏检 `CONTROL_MODE = -1` 与 `Lgiz.d` 硬编码 `STATISTICS_OIS_DATA_MODE = 1` 均无任何偏好开关分支。
   - 关闭 `pref_ois_key=0` 对 `Lgiz.d` 无效，且会连带关闭主摄/长焦硬件光学防抖（`LENS_OPTICAL_STABILIZATION_MODE`）。
3. **❌ LSPosed 直接注入 `com.agc.gcam88` 进行运行时 Hook（已实证撞墙）**
   - 虽已成功构建并注入轻量模块 Hook `kte.g(kea, kea)`，但 `AGC8.8.224_V8.0.apk` 内置了 Google Play 的 **`libpairipcore.so`**。
   - 单变量对照实测：即使通过热配置关闭所有 Hook（日志确认 `no hooks registered`），只要 LSPosed / LSPlant 注入 `com.agc.gcam88`，`libpairipcore.so` 加载后 8ms 即在 `pc 0x36278` 触发 `SIGSEGV (SEGV_ACCERR)` 启动秒退。直接重打包重签名该 APK 亦面临同一保护冲突。

### ✅ 最终采纳技术路线：KernelSU Overlay 挂载“最小非法值自愈版” `libsomc_camerahal.so`
- **核心设计思想**：仿照 Sony HAL 自己在 `validateCaptureSettings` L8103 对非法 `CONTROL_AE_MODE` 自动改写为 `1 (ON)` 并放行的原生机制，仅在**绝对非法值**拒帧分支处做原位自愈重写。
- **核心优势**：
  1. **完全不碰 `AGC8.8.224_V8.0.apk` 进程**，零 PairIP 冲突，无需在 LSPosed 中勾选 GCam；
  2. **对原厂相机与所有正常 App 100% 零副作用**：遵守 Camera2 规范的应用永远不会下发 `controlMode=255` 或不支持的 `oisDataMode=1`，完全不进入补丁分支；
  3. **零分区风险、一键回滚**：通过 KernelSU / Magisk 模块 Overlay 挂载至 `/vendor/lib64/libsomc_camerahal.so`，不刷写 `/vendor` 物理分区；
  4. **跨 GCam 版本通用**：不仅修复 AGC 8.8 V8，未来安装 AGC 9.x / LMC / BSG 等其他 GCam 同样直接受益。

---

## 三、问题根因与精确修复清单

### 问题 0（前置基线）：首启预览黑屏 / 闪退
- **现象**：首次启动 AGC 8.8 即报 `camera_device.cpp(8986): Unsupported OisData mode 1.` → `error 4` → Activity 退出。
- **根因**：AGC 模板创建方法 `classes2.dex :: LAGC;->createCaptureRequest` 仅检测 `isOisSupported()`（`LENS_INFO_AVAILABLE_OPTICAL_STABILIZATION` 含 `1`），默认 `pref_ois_data_key=1` 时向预览请求写入 `STATISTICS_OIS_DATA_MODE=1`，而 `pdx206` 全 5 摄均仅支持 `availableOisDataModes=[0]`。
- **修复**：修改 `/data/data/com.agc.gcam88/shared_prefs/com.agc.gcam88_preferences.xml`：
  - `pref_ois_data_key`：`1` → `0`（保持 `pref_ois_key=1` 不动，保留硬件 OIS）。
  - *注：合入下文问题 2 的 HAL 自愈补丁后，即便不改此项也不会再因 `oisDataMode=1` 崩溃。*

---

### 问题 1（Step 1）：点击对焦（Tap-to-Focus）崩溃
- **现象**：主摄/超广/长焦点击取景器对焦即闪退（非 Java/Native 崩溃，系 HAL 拒帧返回 `-22 EINVAL` → `Camera device error 4` → AGC 主动 `finish()`）。
- **HAL 报错原文**：`camera_device.cpp(7787): validateCaptureSettings: Unsupported control mode 255.`
- **代码级根因（原版 Google Camera 8.8 Pck 3A 框架缺陷）**：
  1. 全部 5 个点击对焦控制器（Photo `Lggt`/`Lggw`、Video `Lcqh`/`Lcqj`、Timelapse `Lhny`）通过 `Lkfr.b()` 初始化 3A 局部更新（所有字段哨兵初值为 `Lkfr.a = Integer.valueOf(-1)`），仅填写 `AF_MODE`/`AF_REGIONS`/`AE_REGIONS`，未写 `CONTROL_MODE`，经 `Lken.l()` 绕过 `Lkfs` 增量合并层。
  2. 唯一共同 3A 校验合并方法 **`classes.dex :: Lkte;->g(Lkea;Lkea;)Lkea;`** 校验并回退了其余 7 个字段，**唯独漏检 `CONTROL_MODE` (`Lkea.d()`)**。
  3. `-1` 透传至 `CaptureRequest.Builder.set(CONTROL_MODE, -1)`，在 Native Metadata 中截断为 `uint8_t(0xFF) = 255`，被 Sony HAL 严格校验拦截。
- **精确原位 ARM64 补丁（`libsomc_camerahal.so` `0x65b98..0x65bef`，共 83 字节变化）**：
  - **关键避坑**：`validateCaptureSettings` 内另有 **49 条其他报错分支**直接 `b 0x65bf0` 尾合并共用错误打印与返回逻辑，因此补丁严格限制在 `0x65b98..0x65bef`，**`0x65bf0..0x65bfc` 原样保留不动**。
  - 补丁逻辑：
    ```asm
    65b98: ldr  w9, [sp, #104]        ; 读取 controlMode（规避 cbz x8 跳过加载的风险）
    65b9c: cmp  w9, #0xff             ; 仅拦截 255(0xFF)，其余非法值仍返回 -22
    65ba0: b.ne 65bd8
    65ba4: add  x1, sp, #0x70         ; 复用已废弃的 availableModes 栈槽读取 sceneMode
    65ba8: mov  x0, x19               ; this = CameraMetadata*
    65bac: str  wzr, [sp, #112]
    65bb0: bl   getControlSceneMode@plt (0xd0080)
    65bb4: mov  w1, #0x1              ; 默认 AUTO(1)
    65bb8: cbnz w0, 65bc8             ; 读取失败则保持 AUTO(1)
    65bbc: ldr  w9, [sp, #112]
    65bc0: cmp  w9, #0x1              ; sceneMode == FACE_PRIORITY(1)?
    65bc4: cinc w1, w1, eq            ; 是 -> USE_SCENE_MODE(2)；否 -> AUTO(1)
    65bc8: str  w1, [sp, #104]        ; 同步局部栈槽 [sp, #0x68]
    65bcc: mov  x0, x19
    65bd0: bl   CameraMetadata::setControlMode (0x7762c)
    65bd4: b    65dac                 ; 跳回正常校验主流程
    65bd8: mov  w22, #-22             ; 非 255 的其他非法值照旧拒帧
    65bdc: b    65d18
    ```
- **实机验收证据（Step 1 验证记录）**：
  - 主摄 / 超广 / 长焦三摄均 0 条 HAL 错误；`cmd media.camera watch` 证实主摄 `f208→f209` 与长焦 `f34→f60` 真实完成 `AF_TRIGGER=START → ACTIVE_SCAN → FOCUSED_LOCKED` 并干净恢复 `CONTINUOUS_PICTURE + USE_SCENE_MODE`；基础 HDR+ 零回归出片。

---

### 问题 2（Step 2）：HDR+ 增强（HDR+ Enhanced）拍照崩溃
- **现象**：切换「HDR+ 增强」按快门即闪退；不仅主摄触发，**无 OIS 硬件的超广角（ID 4）同样触发**。
- **HAL 报错原文**：`camera_device.cpp(8986): validateCaptureSettings: Unsupported OisData mode 1.`
- **代码级根因**：
  - 全包 4 个 DEX 共 4 处写入 `STATISTICS_OIS_DATA_MODE`，0 处查询 `availableOisDataModes`。
  - `pref_ois_data_key=0` 仅影响模板阶段 `LAGC;->createCaptureRequest`（故预览不崩）；而 HDR+ 增强 / Night Sight / Astro / Shasta 的 payload burst 构造器 **`classes2.dex :: Lgiz;->d(Lkem;FrameRequest;Lkou;)Lgxb;`（`@0131..0135`）** 无条件硬编码写入 `STATISTICS_OIS_DATA_MODE = 1`（同源还有延时摄影 `classes.dex :: Lhos;->c` `@00fe..0108`），在 `Lkjl;->l` 阶段覆写模板。
  - 读取侧全包仅 1 处（`classes.dex :: Lnsc;->j`），原生安全兼容 `oisDataMode == 0/null`（跳过 OIS 样本、正常写入 `gyro_samples`），改写为 `0` **零降级 HDR+ 多帧 RAW 合成、零影响硬件 OIS 防抖**。
- **精确原位 ARM64 补丁（`libsomc_camerahal.so` `0x69718..0x6972b`，仅 5 条指令 / 20 字节）**：
  - 全函数入边扫描确认 `0x69718..0x69770` 无任何其他尾合并跳入；`0x697d4` 放行点不依赖任何 caller-saved 寄存器。
  - 补丁逻辑：
    ```asm
    69718: stur wzr, [x29, #-176]     ; 同步局部栈槽 oisDataMode = 0 (OFF)
    6971c: mov  w1, wzr               ; StatisticsOisDataMode::OFF = 0
    69720: mov  x0, x19               ; this = CameraMetadata*
    69724: bl   CameraMetadata::setStatisticsOisDataMode (0x88a7c)
    69728: b    697d4                 ; 跳回正常校验主流程（DISTORTION_CORRECTION_MODE）
    ```
- **实机验收证据（Step 2 验证记录）**：
  - 主摄 / 超广 / 长焦依次执行「点击对焦 + HDR+ 增强」组合测试：全程 0 条 HAL 报错；
  - `libgcam` 日志证实三摄均真实完成 **6+ 帧手动曝光 RAW payload 捕获与合成**（主摄/超广 100ms × 6+ 帧，长焦 194ms × 6+ 帧）；
  - 三张高清成片均通过有效 JPEG 校验：主摄 `4.24 MB`、超广 `6.55 MB`、长焦 `4.34 MB`。

### 问题 3（Step 3）：右侧冗余第 4 个 `1.0x` 按钮黑屏 & 前置摄像头 `ID 1` 无画面（原生 RAW16 解锁）

#### 3.1 右侧冗余第 4 个 `1.0x` 按钮黑屏
- **根因**：它不是前置，而是冗余逻辑多摄 **`ID 0`（`physicalIds=[2, 3]`）**，AGC 在 `eth.apply → kfg.u → kfa.<init>` 抛 NPE 导致 `FrameServer-0` 提前关闭。
- **修复**：在 `com.agc.gcam88_preferences.xml` 中将 `pref_camera_id_list_key` 从 `{0, 2, 3, 4}` 改为 **`{2, 3, 4}`**（在合入 Step 4A 后改为 **`{1, 2, 3, 4}`**），右侧镜头列表精准收敛为 3 个物理后摄（`1.0x / 0.7x / 2.4x`）。

#### 3.2 前置摄像头 `ID 1` (`S5K4H7`) 黑屏 → 解锁索尼隐藏的原生 `3264×2448 RAW16`
- **黑屏直接根因**：Sony 出厂在 `/vendor/camera/supported.dat` 里关闭了前置 `ID 1` 的 RAW 与手动传感器标志；而 `AGC 8.8` 的 `libagc.so`（`0x6700b0`）在本机强锁 `getImageFormatArr=[32]`（`RAW_SENSOR`），导致 `glv.get(122)` 对 ID 1 查找 RAW 流尺寸返回 `null` 抛 NPE。
- **底层硬件/HAL 关键发现**：
  - `libsomc_camerahal.so` 的 `configureStreams`/`validateStreamConfig` 并未封杀前摄 RAW；`/vendor/camera/CHI08BS1/` 校准与 `raw*` 文件（35 个）与后摄齐备；`libexcal_system.so` 加载 `supported.dat` **无任何 CRC/签名校验**。
  - 更惊喜的是，索尼早已在 `supported.dat` 中为 `ID 1` 填好了完整的出厂传感器校准值（`GRBG`、`whiteLevel=1023`、`maxAnalogSensitivity=640`、`ISO [40,800]`、`exp [0.1ms,100ms]`），仅把两个开关字节置 `0`！
- **精确最小修复（合入 `v0.3-step3` 及后续统一模块）**：
  1. **`/vendor/camera/supported.dat`（仅修改 Camera 1 块内 18 字节）**：
     - `0x504f (+0x0007)`：`0 → 1`（开启 `MANUAL_SENSOR + READ_SENSOR_SETTINGS`）
     - `0x6904 (+0x18bc)`：`32 → 33`（流表计数 +1）
     - `0x7088 (+0x2040)`：填入 60 字节 `0x04000000 (RAW16)` `3264×2448` 流条目
     - `0x8931 (+0x38e9)`：`0 → 1`（开启 `RAW` 能力位与全部 RAW 静态元数据）
  2. **`/vendor/lib64/libsomc_camerahal.so`（Step 3 新增 `0x67ee8..0x67efb`，仅 5 条指令 / 20 字节，对应 L8578）**：
     - 解决解锁前摄流后 Frame 0 撞上的 `camera_device.cpp(8578): Unsupported optical stabilization 1`（AGC 对无 OIS 前摄下发了 OIS=1）：仅当未命中 `availableOpticalStabilization` 进入报错分支时，调用 `CameraMetadata::setLensOpticalStabilizationMode(0)` (`0x7c9b4`) 改写为 `OFF(0)` 并跳回 `0x67f44`（支持 OIS 的主摄/长焦零影响）。
  3. **AGC 偏好刷新**：在 `pref_all_camera_id_list_key` 中补入 `1`（`{0, 1, 2, 3, 4}`），使 AGC 扫描并缓存前置 `ID 1`，消除 `libagc.so` `GetCameraIdBySensorSize` 空指针 panic。
- **实机验收证据（前摄 RAW 实验验证记录）**：
  - 前置 `ID 1` `configureStreams` 接受 `960×720 PREVIEW + 3264×2448 YUV + 3264×2448 RAW16`，预览与 RAW 流同步 **29.33 FPS**（`Frames produced: 126 / 125`）。
  - 前置 **HDR+ 增强自拍** 零崩溃，正常输出 `AGC_20261225_104332908.jpg`（`3.65 MB`, `2448×3264`，视觉复核画质锐利、色彩自然无偏绿/偏紫），前后摄切换及后置三摄零回归。

### 问题 4（Step 4A & Step 4B）：前摄无法切回后摄 & 切超广角 `0.7x (ID 4)` 偶发闪退 + 咔哒声

#### 4.1 Step 4A：切到前摄后无法切回后摄（纯配置遗漏）
- **根因**（`CameraSwitchButton$1.onClick` & `Lens.getAuxKey`）：`pref_camera_id_list_key` 此前为 `{2, 3, 4}`（缺少 `"1"`），导致切到前摄时 `Lens.getAuxKey("1")` 查不到返回默认值 `0`（主摄 ID 2），下次点切换按钮误判当前仍在后摄，无限循环重启到前摄。
- **修复**：在 `com.agc.gcam88_preferences.xml` 中将 `pref_camera_id_list_key` 改为 **`{1, 2, 3, 4}`**（右侧 `CameraSwitchView` 因 `isShowFront=false` 自动跳过前摄，仍保持 3 颗后摄按钮）。
- **实机验证**：`Device 2 (aux=0, front=0)` → 切换 → `Device 1 (aux=3, front=1)` → 切换 → `Device 2 (aux=0, front=0)` 双向切换正常。

#### 4.2 Step 4B：切超广角 `0.7x (ID 4)` 偶发闪退 + 咔哒声（Sony 原厂 `RawConv::doStop()` 跨会话 UAF）
- **实机证据（`tombstone_14~16`）**：
  - 3 次闪退均为 `vendor.somc.hardware.camera.provider@1.0-service` 在 `excal:RawConv` 线程发生 `SIGSEGV`（`libexcal_raw_conv_plugin.so :: excalibur::RawConv::onPrivateResultEvt+116`，`0x1c5b8/0x1c5bc`），全部发生在从 ID 2/3/1 切换并 `CONNECT device 4` 约 1 秒后（fault addr 分别为 `0x0`、`0x355f47512d` / Scudo `"MPG_5"`、`0xe0`）。
  - HAL 崩溃后被 `init` 拉起重启会对主摄/长焦 OIS/VCM 电机做硬复位重新上电，造成连续“咔哒咔哒”声。
- **反汇编根因**：AGC 切镜头自杀重启（`Binder died`）触发紧急停止时，`RawConv::doStop()`（`0xdb18`）关闭了 `cammw_imgcnv` 并清零 `[x19+1820]`，但**漏掉了清空成员链表 `mRawConvInfoList`（`+0x808`）**；残留的 6~8 个悬垂 `ImageBuf*` 节点在打开 `device 4` 首帧回调进入 `onPrivateResultEvt()` 时被解引用触发 UAF。
- **精确最小修复（[`scripts/patch_rawconv_step4b.py`](../scripts/patch_rawconv_step4b.py)，合入 `v0.4-step4` 及 `v0.5-step5`）**：
  - 在 `/vendor/lib64/camera/libexcal_raw_conv_plugin.so` 的 `0xdb50`（4 B）跳转到 `LOAD 02` RX 段尾零填充代码洞 `0x2d780..0x2d7f7`（114 B，共 118 字节 diff，SHA256 `d03dc888...`）：
  - 先清零 `[x19, #1820]`；快路径检查 `mCount ([x19, #2216]) == 0` 立即返回（零开销）；非空时持锁 `AutoLock(x19+0x810)` 循环调用 `PtrLockList::erase`（`vtable[16] = 0x20874`）摘除释放链表节点并用 `PAL_MemFreeEx(info, 0)` 释放 16B `RawConvInfo`，**绝不解引用 `ImageBuf*`**。
- **实机验证**：
  - 热挂载后执行 2 组共 **14 轮连续压力切换**（涵盖 `1.0x / 2.4x / 前摄 → 0.7x` 全部 7 次切入及前后往返）：`provider` PID 全程未重启、0 新增 tombstone、0 崩溃，并在 0.7x 实拍 2 张 HDR+ 增强成片（`7.3 MB` / `6.9 MB`）正常落盘。

### 问题 5（Step 5）：主摄 `1.0x (ID 2)` 直拍太阳/极端强高光闪退 → 不出成片 & 偶发弹“应用停止运行”

#### 5.1 三层完整根因证据链
1. **第 1 层（v0.4 直接闪退）**：
   - 实机日志：`camera_device.cpp(9122):validateCaptureSettings: Unsupported sensor exposure time value 40000 range (100000, 1000000000)` → 返回 `-22` 触发 `Camera device 2 error 4` 直接退出。
   - 超广（ID 4）与长焦（ID 3）因属于 `LIMITED` 硬件等级，HAL 的 `isHwLevelFull()` 门控自动跳过 `L9122 / L9150 / L9178` 范围硬拒校验。
2. **第 2 层（仅做 L9122 上钳至 `100,000 ns` 时转完 HDR+ 圈不出成片）**：
   - 逆向 `libgcastartup.so` 证实：尽管 Java 层 `MetadataConverterUtil` 已正确将 `0.1f ms` 写入 `gcam::StaticMetadata + 212`，`libgcastartup.so`（`0x26265b0 / 0x2627308 / 0x1dcf708`）内部仍硬编码常量 **`kMinExposureTimeMs = 0.04f` (`40,000 ns`)** 构建 AE 下限。
   - `gcam::CheckRequestConsistency`（`0x1dd20c8`，`shot.cc:1504`）唯一致命返回条件为 `act_tet <= req_tet * (1.0 + max(1.0 / round(iso_min), 0.02))`（主摄 `ISO 64` 下严格仅容许 **+2%** 上偏，不拒下偏）；若被上钳至 `0.1 ms`，`0.1 > 0.04 * 1.02` 导致全部 6 帧 RAW 被判废触发 `AbortShot`。
   - **重大排雷**：逆向 `libagc.so`（`0x65301c / 0x656d6c`）发现 AGC 8.8 内置 `skipmetadatacheck` (`0x24dad60`) 与 `with_tet_mismatch` (`0x24ff53c`) 目标偏移已过时错位，指向 `libgcastartup.so` 无关指令，严禁开启！
   - **底层硬件实证**：Sony 出厂仅在 `supported.dat`（`+0x3718` `0.1f` ms）人为限制了第三方 Camera2 最小曝光为 `1/10,000 s (100,000 ns)`，而 `IMX557` + `Excalibur` 硬件原生支持低至 **`20,000 ns` (`0.02 ms` / `1/50,000 s`)** 的电子快门！实机以 `AE_MODE=OFF, ISO=64, 4032x3024 RAW16` 逐档探测 `20,000 ~ 100,000 ns` 共 10 档（含 `40,000 ns` 与 `46,513 ns`），10/10 正常出帧且回读 `actual_ns` 按 `1 µs` 向下取整（`40000 -> 40000`, `46513 -> 46000`，`actual / req <= 1.000 <= 1.02`），0 条行数超界警告。
3. **第 3 层（强光按快门偶发弹出“应用停止运行”对话框）**：
   - 实机 `dropbox` 证实：相机主进程并未崩溃，而是每次废片进入 `CAM_ShotFailureHdlr` 后由 `classes.dex :: Lchn;->a` 拉起唯一声明 `android:process=":crash_report"` 的后台服务 `SilentFeedbackService`；因单包化 APK 缺失该子进程所需的 PairIP 字节码资产 `qNYRSawD6QXgskJf`，子进程启动即崩，连续两次即触发系统弹窗。

#### 5.2 精确根治方案（合入 `v0.5-step5` 统一模块 + 组件加固）
1. **解锁 `supported.dat` 主摄 `Camera 0 (0x0001c)` 与 `Camera 2 (0x0a074)` 原生 `20,000 ns (0.02 ms)` 曝光下限（新增 14 B diff，合计 32 B diff，SHA256 `5b727f7d...`）**：
   - `cam + 0x36fc`：LE `uint32` `100000 → 20000`（`SonyTagSensorInfoExposureTimeRange` 下限 `20,000 ns`）
   - `cam + 0x3718`：LE `float32` `0.1f (0x3dcccccd) → 0.02f (0x3ca3d70a)`（`makeStaticMetadataInternal @ 0x59070` 生成 `ANDROID_SENSOR_INFO_EXPOSURE_TIME_RANGE` `0xf0003` 下限 `20,000 ns`）
   - 既使 `libgcam` 的 `0.04 ms` 请求 100% 原生通过 `CheckRequestConsistency`，又比 `0.1 ms` 多保留 **+1.32 EV** 真实太阳/强光高光细节。
2. **保留 `libsomc_camerahal.so` Step 5 硬件边界原位钳位（[`scripts/patch_hal_step5.py`](../scripts/patch_hal_step5.py)，SHA256 `75658db1...`，共 226 B diff）**：
   - 对 `L9122` (`SENSOR_EXPOSURE_TIME`)、`L9150` (`SENSOR_FRAME_DURATION`)、`L9178` (`SENSOR_SENSITIVITY`) 动态按静态元数据 `[min, max]`（现主摄曝光为 `[20,000 ns, 1.0 s]`，ISO `[64, 3200]`）做原位 `csel` 钳位并写回 `CameraMetadata`（保留 `0x69e20..0x69e30` 共用尾出口），彻底兜底极暗光/天文或超短快门越界闪退。
3. **禁用损坏的 `SilentFeedbackService`（纵深防御消除误弹窗）**：
   - DEX 逆向证实 `Lchn;->a` 先调用 `pm.getPackageInfo(pkg, GET_SERVICES)`（不含 `MATCH_DISABLED_COMPONENTS`），执行 `pm disable com.agc.gcam88/com.google.android.apps.camera.app.silentfeedback.SilentFeedbackService` 后主进程直接安全返回、绝不拉起 `:crash_report`。
4. **独立回归验证**：
   - 四颗物理镜头（1.0x / 0.7x / 2.4x / 前置 RAW16）取景、对焦、切换及 5 张 HDR+ 实拍全部合法落盘，全程 `provider` 0 重启、0 tombstone、0 `am_crash`、0 `E camera-hal`、0 `E libgcam`。

---

## 四、最终产物、重建与安装 / 回滚手册

### 1. 仓库关键文件
- **模块元数据**：[`module/module.prop`](../module/module.prop) + [`module/README.md`](../module/README.md)（`id=pdx206_camhal_fix`, `name=Xperia 5 II (pdx206) GCam HAL & RAW Fix`, `author=Hyoko & Gemini`, `version=v0.5-step5`）
- **可复现构建脚本**：[`scripts/patch_hal_step5.py`](../scripts/patch_hal_step5.py) + [`scripts/patch_rawconv_step4b.py`](../scripts/patch_rawconv_step4b.py) + [`scripts/build_module.py`](../scripts/build_module.py)
- **原始文件预期 SHA256（需自行从设备 `adb pull` 至 `orig/`）**：
  - `libsomc_camerahal.so`：`72ea4bb24659f3fa6cdb64cda7f7225ee7eee46b0b816f1e18f3274e83ac6573`（`1,051,881 B`）
  - `supported.dat`：`24b307b9efdab48d36be563245e80f36687262b17c4f9e0398ad00114b8e74a9`（`123,340 B`）
  - `libexcal_raw_conv_plugin.so`：`22646811ed01be57057f910b0c03fdfcadb0c93c7550f02140465659ad55b637`（`200,056 B`）
- **补丁后产物 SHA256**：
  - `libsomc_camerahal_step5.so`：`75658db11d4447673ed19dd99cbd95121da2b429a078b4f6909cfb6b21bc5ff5`（`226 B` diff）
  - `supported_v0.5.dat`：`5b727f7d5291b619d1e577c9d7d4e2f0400283dec600bea9a5f8f5d2b0a6724b`（`32 B` diff）
  - `libexcal_raw_conv_plugin_step4b.so`：`d03dc88896bdbb592a22be5be0625f622af972a92632add3261b3900d3d52f1f`（`118 B` diff）
- **HAL 全量校验边界文档**：[`docs/validateCaptureSettings_report.md`](validateCaptureSettings_report.md)（261 条错误分支全量反汇编清单）

### 2. 重新生成模块包
```bash
python3 -u scripts/build_module.py
# 输出: build/pdx206-camhal-fix-v0.5-step5.zip
```

### 3. 安装、免重启热加载与一键回滚
- **常规安装（重启生效）**：在 Magisk / KernelSU 管理器刷入 `pdx206-camhal-fix-v0.5-step5.zip` 并重启手机，可选执行一次 `adb shell su -c "pm disable com.agc.gcam88/com.google.android.apps.camera.app.silentfeedback.SilentFeedbackService"`（系统自动持久化）。
- **ADB 免重启热加载（保持无线 ADB 不断线）**：
  ```bash
  adb push build/pdx206-camhal-fix-v0.5-step5.zip /data/local/tmp/
  adb shell su -c "/data/adb/ksud module install /data/local/tmp/pdx206-camhal-fix-v0.5-step5.zip && rm -f /data/local/tmp/pdx206-camhal-fix-v0.5-step5.zip"
  adb shell su -c "pm disable com.agc.gcam88/com.google.android.apps.camera.app.silentfeedback.SilentFeedbackService"
  adb shell su -c "am force-stop com.agc.gcam88; stop cameraserver; stop vendor.somc.hardware.camera-provider-1-0"
  adb shell su -c "umount -l /vendor/lib64/libsomc_camerahal.so 2>/dev/null; umount -l /vendor/camera/supported.dat 2>/dev/null; umount -l /vendor/lib64/camera/libexcal_raw_conv_plugin.so 2>/dev/null"
  adb shell su -c "chcon u:object_r:vendor_file:s0 /data/adb/modules_update/pdx206_camhal_fix/system/vendor/lib64/libsomc_camerahal.so /data/adb/modules_update/pdx206_camhal_fix/system/vendor/camera/supported.dat /data/adb/modules_update/pdx206_camhal_fix/system/vendor/lib64/camera/libexcal_raw_conv_plugin.so"
  adb shell su -c "mount -o bind /data/adb/modules_update/pdx206_camhal_fix/system/vendor/lib64/libsomc_camerahal.so /vendor/lib64/libsomc_camerahal.so && mount -o bind /data/adb/modules_update/pdx206_camhal_fix/system/vendor/camera/supported.dat /vendor/camera/supported.dat && mount -o bind /data/adb/modules_update/pdx206_camhal_fix/system/vendor/lib64/camera/libexcal_raw_conv_plugin.so /vendor/lib64/camera/libexcal_raw_conv_plugin.so"
  adb shell su -c "start vendor.somc.hardware.camera-provider-1-0 && sleep 4 && start cameraserver"
  ```
- **一键回滚**：
  1. 在 Magisk / KernelSU 管理器中禁用或移除 `Xperia 5 II (pdx206) GCam HAL & RAW Fix` 后重启即可 100% 恢复原厂 `/vendor` 状态。
  2. 如需恢复 `SilentFeedbackService`：`adb shell su -c "pm enable com.agc.gcam88/com.google.android.apps.camera.app.silentfeedback.SilentFeedbackService"`。

---

## 五、后续拓展排雷预警（来自 `libsomc_camerahal.so` 静态全量分析）

若后续测试**极暗光 / 夜视（Night Sight）/ 延时摄影 / 前置摄像头**再次遇到 `validateCaptureSettings` 拒帧，可直接对照以下已查明的高风险边界点按同样方式精准处理：

| 风险项 | HAL 行号 | Sony HAL 实机限制 | 可能触发场景 |
| :--- | :--- | :--- | :--- |
| `SENSOR_SENSITIVITY` / `SENSOR_EXPOSURE_TIME` | L9122 / L9150 / L9178 | 主摄 ISO `[64, 3200]`、曝光 `<=1.0s`；长焦 ISO `[25, 1000]`、`<=100ms`；超广 ISO `[50, 1600]`、`<=100ms` | 极暗光夜视 / 天文长曝超界 |
| `HOT_PIXEL_MODE` | L9055 | 仅支持 `[1, 2]`（**不支持 `0=OFF`**） | 部分 GCam 模式显式关闭坏点校正 |
| `NOISE_REDUCTION_MODE` / `EDGE_MODE` | L8688 / L9213 | 仅支持 `[0, 1, 2]`（不支持 `ZSL=3/4`） | 开启 ZSL / 特定处理管线 |
| `CONTROL_CAPTURE_INTENT = 5 (ZSL)` | L7818 | 全 5 摄缺 REPROCESSING 能力，必拒 | 开启硬 ZSL Intent |
| `CONTROL_POST_RAW_SENSITIVITY_BOOST` | L8056 | 仅允许 `[100, 100]` | 特殊增益配置 |
| 前置摄像头 ID 1 | — | 原厂 `LIMITED` 且无 RAW 输出流（已通过 Step 3 解锁） | AGC `CamerasFinder.scanAllCameras` 扫 RAW 数组抛 NPE |
