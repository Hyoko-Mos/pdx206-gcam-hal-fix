# `libsomc_camerahal.so` `validateCaptureSettings` 全量校验与拒帧边界表

## 1. 目标函数定位与调用机制
- **目标二进制**：`/vendor/lib64/libsomc_camerahal.so`（Sony Xperia 5 II `pdx206`，AArch64 ELF，BuildID `4377100f76eb03ef9f0daae279acb663`）
- **导出符号**：`camerahal::CameraDevice::validateCaptureSettings(camerahal::CameraMetadata*)` (`_ZN9camerahal12CameraDevice23validateCaptureSettingsEPNS_14CameraMetadataE`)
- **地址与规模**：`0x065934` ~ `0x06e290`（`35164` 字节 / `8791` 条指令），对应源码 `vendor/semc/system/camera-platform/hal/hal3/camera_device.cpp` **L7732 ~ L10560**，共 **261 处** `ANDROID_LOG_ERROR` 日志点。
- **唯一调用方**：`camerahal::CameraDevice::processRequest(camera3_capture_request const*)` @ `0x064fdc`。
- **返回值语义**：函数尾（`0x065d84`）执行 `mvn w8, w22; lsr w0, w8, #31` 返回 `bool`；任何校验失败（多置 `w22 = -22` 即 `-EINVAL`，仅 L8545 置 `-19` 即 `-ENODEV`）均跳转到 `0x065d18` 打印 `L10560: validateCaptureSettings failed.` 并返回 `false(0)`，随后 `processRequest` 立即拒帧。
- **枚举值核验**：反汇编 `getControlMode` (`0x1000f`)、`getControlCaptureIntent` (`0x1000d`)、`getRequestAvailableCapabilities` (`0xc000c`)、`getInfoSupportedHardwareLevel` (`0x150000`)、`getStatisticsOisDataMode` (`0x110011`)、`getHotPixelMode` (`0x60000`)、`getDistortionCorrectionMode` (`0x1b0000`) 均证实**直接读取原始 AOSP `uint8_t` 值，无枚举重映射**。

---

## 2. 全量校验分支与拒帧边界总表（L7732 ~ L10560）

> 注：“可选(`-ENOENT`跳过)”指 `get*()` 返回 `-2` 时跳过校验，仅当请求显式携带该 Key 时才触发值域检查；“必填”指请求缺失即拒帧。实机白名单摘自原厂 `dumpsys media.camera`（Cam0=后置逻辑主摄 FULL，Cam1=前置 LIMITED，Cam2=后置物理主摄 FULL，Cam3=长焦 LIMITED，Cam4=超广角 LIMITED）。

### A. 入口与核心 Control / Scene 门控（L7732 ~ L7959）
| 源码行号 | 地址 | 校验 Key / 项 | 必填性 & 门控 | 判定逻辑与报错串 | `pdx206` 实机放行边界 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| L7732 | `0x065a50` | `pMetadata` | 必填 | `pMetadata == nullptr` → `pMetadata is invalid.` (`-22`) | 非空 |
| L7739/7745 | `0x065ab4/b10` | 静态 `supportedHardwareLevel` / `availableCapabilities` | 内部读取 | 读取失败报错；缓存 `w23 = hasCapability(RAW=3)` | Cam0/2/3/4 有 RAW；Cam1 原厂无（Step 3 已解锁） |
| L7761 | `0x065c58` | `ANDROID_REQUEST_ID` | **必填** | 缺失报错 `Fail get Request id.` | Framework 自动填充 |
| **L7768~7787** | **`0x065b38`~`0x065bf4`** | **`ANDROID_CONTROL_MODE` (`0x1000f`)** | **必填** | 动态遍历静态 `android.control.availableModes`；未命中 → **`Unsupported control mode %d.`** (`-22`) | **Cam0/2/3/4: `[0,1,2,3]`**；**Cam1: `[0,1,2]`**（**全镜头不支持 `4=USE_EXTENDED_SCENE_MODE`**，Cam1 不支持 `3=OFF_KEEP_STATE`） |
| **L7798~7818** | **`0x065db8`~`0x0661a8`** | **`ANDROID_CONTROL_CAPTURE_INTENT` (`0x1000d`)** | **必填** | 1) 值 `>=8` → `Invalid CaptureIntent.`<br>2) `==5 (ZSL)` 需 `cap ∈ {4(PRIVATE_REPROC), 7(YUV_REPROC)}`<br>3) `==6 (MANUAL)` 需 `cap == 1(MANUAL_SENSOR)`<br>未满足 → **`Unsupported capture intent %d.`** (`-22`) | **全 5 镜头均无 REPROCESSING 能力，`intent=5(ZSL)` 100% 必拒！** Cam1 原厂无 `MANUAL_SENSOR`，`intent=6` 必拒 |
| L7830~7851 | `0x065f18`~`0x066038` | `STATISTICS_FACE_DETECT_MODE` | 可选 | 对照 `availableFaceDetectModes` → `Unsupported face detect mode %d.` | 全镜头 `[0, 1]`（不支持 `2=FULL`） |
| L7863 | `0x066044` | 静态 `minimumFocusDistance` | 内部读取 | 失败报错 `Fail get minimum focus distance.` | Cam0/2/4=`10.0`，Cam3=`2.0`，Cam1=`0.0` |
| L7872~7895 | `0x06607c`~`0x0665bc` | `CONTROL_SCENE_MODE` | 门控：`controlMode == 2` | 必填；需在 `availableSceneModes` 内（`Unsupported scene mode %d.`）且 `!= 0`（`Scene modes is disabled.`） | `[3,4,5,6,8,9,12,13,14,16,18,1]`（不含 `0`） |
| **L7913** | **`0x066260`~`0x06655c`** | `CONTROL_MODE == 3` 能力门控 | 门控：`controlMode == 3 && hwLevel == LIMITED(0)` | 必须同时具备 `MANUAL_SENSOR(1)` **且** `MANUAL_POST_PROCESSING(2)` → **`Unsupported capabilities.`** (`-22`) | **Cam3(长焦)/Cam4(超广角) 为 LIMITED 且缺 `MANUAL_POST_PROCESSING`，下发 `CONTROL_MODE=3` 必在 L7913 拒帧！** |
| L7924~7959 | `0x06636c`~`0x066bf8` | `CONTROL_AE/AF/AWB_MODE` & `sceneModeOverrides` | 门控：`controlMode ∈ {1,2}` | `controlMode==1` 或 (`==2 && sceneMode==1`)：强制读取请求内 AE/AF/AWB mode（缺失即 L7924/7930/7936 拒帧）；`controlMode==2 && sceneMode!=1`：查 `sceneModeOverrides`（越界 → L7959 `Unsupported override mode.`）。**若 `controlMode ∈ {0,3}`，直接跳过下方整段 3A(L7973~L8344) 跳至 L8362！** | 见下表 3A 分项 |

### B. Control / 3A / Flash / JPEG / Lens / Scaler（L7973 ~ L8617）
| 源码行号 | 地址 | 校验 Key | 必填性 & 门控 | 判定逻辑与报错串 | `pdx206` 实机放行边界 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| L7973~7994 | `0x066794`~`0x066a30` | `CONTROL_EFFECT_MODE` | 可选；`controlMode ∈ {1,2}` | 对照 `availableEffects` → `Unsupported effect mode %d.` | 全镜头 `[0,1,2,3,4,5]` |
| L8007~8028 | `0x066b34`~`0x066d04` | `CONTROL_VIDEO_STABILIZATION_MODE` | 可选；`controlMode ∈ {1,2}` | 对照 `availableVideoStabilizationModes` → `Unsupported video stabilization mode %d.` | 全镜头 `[0, 1]` |
| **L8041~8056** | **`0x066f40`~`0x067188`** | **`CONTROL_POST_RAW_SENSITIVITY_BOOST`** | 可选；`controlMode ∈ {1,2}` | 闭区间 `[min, max]` 校验 → **`Unsupported ControlPostRawSensitivityBoostRange %d.`** | **Cam0/2/3/4 均为 `[100, 100]`**（非 `100` 必拒！Cam1 无此 key 读取范围将失败） |
| L8069~8107 | `0x066818`~`0x067258` | `CONTROL_AE_MODE` | 门控：`controlMode ∈ {1,2}` | 对照 `aeAvailableModes`；**特殊机制**：未命中时若 `1(ON)` 在可用列表内，仅打 L8103 `Unsupported ae mode %d set, use ControlAeMode_On insteaded` 并**原地改写为 `1(ON)` 放行**！仅当 `1` 不可用才 L8107 拒帧 | 全 5 镜头均含 `1(ON)` → **不会拒帧**（但 Cam2/3/4 无 flash AE 模式会被降级为 `ON`） |
| L8121~8130 | `0x067288`~`0x067374` | `CONTROL_AE_REGIONS` | 可选；`controlMode∈{1,2} && aeMode!=0` | 若 `maxRegions.ae >= 1` 则要求 `count <= maxRegions.ae` → `Unsupported ae regions count %d max region count %d.` | 全镜头 `maxRegions.ae = 1`（`count > 1` 拒帧） |
| L8147~8168 | `0x06747c`~`0x0675a0` | `CONTROL_AE_ANTIBANDING_MODE` | 可选；`aeMode != 0` | 对照 `aeAvailableAntibandingModes` → `Unsupported antibanding mode %d.` | 全镜头 `[0, 3, 1, 2]` |
| L8181~8196 | `0x0677b4`~`0x0679a8` | `CONTROL_AE_EXPOSURE_COMPENSATION` | 可选；`aeMode != 0` | 闭区间校验 → `Unsupported ae compensation value %d range (%d, %d).` | 全镜头 `[-6, 6]` |
| **L8209~8253** | **`0x067a68`~`0x0680e0`** | **`CONTROL_AE_TARGET_FPS_RANGE`** | 可选；`aeMode != 0` | HighSpeed 会话匹配 `availableHighSpeedVideoConfigurations` (L8232)；普通会话**精确匹配 `(min, max)` 对** `aeAvailableTargetFpsRanges` → **`Unsupported target fps range (%d, %d).`** (L8253) | 后置仅支持 `(1,10),(10,10),(1,15),(15,15),(1,24),(24,24),(1,25),(25,25),(1,30),(30,30),(1,60),(60,60)`（**无 `(7,30)/(12,30)/(15,30)/(24,30)/(30,60)`！**） |
| L8266~8277 | `0x0681c0`~`0x068260` | `CONTROL_AWB_MODE` | 门控：`controlMode ∈ {1,2}` | 对照 `awbAvailableModes` → `Unsupported awb mode %d.` | 后置 `[0,1,2,3,5,6,8]`（不含 `4=WARM_FLUORESCENT`, `7=TWILIGHT`）；前置缺 `0(OFF)` |
| L8289~8298 | `0x0682d8`~`0x0683d0` | `CONTROL_AWB_REGIONS` | 可选；`awbMode != 0` | 仅当 `maxRegions.awb >= 1` 才查 count → `Unsupported awb regions count ...` | 全镜头 `maxRegions.awb = 0` → **跳过数量校验，不拒帧** |
| L8313~8324 | `0x068408`~`0x0684ac` | `CONTROL_AF_MODE` | 门控：`controlMode∈{1,2} && minFocusDist > 0` | 对照 `afAvailableModes` → `Unsupported af mode %d.` | 后置 `[0,1,2,4,3]`（不含 `5=EDOF`）；前置 `minFocusDist==0` 跳过 |
| L8335~8344 | `0x068534`~`0x06862c` | `CONTROL_AF_REGIONS` | 可选；`minFocusDist>0 && afMode!=0` | 仅当 `maxRegions.af >= 1` 才查 `count <= maxRegions.af` → `Unsupported af regions count ...`（**不查坐标/权重**） | 后置 `maxRegions.af = 32`；前置 `0` 跳过 |
| L8362~8374 | `0x0666e0`~`0x066ac8` | `FLASH_MODE` | 可选；`flashAvailable && (controlMode==0 \|\| aeMode<=1)` | 仅验证读取不报非 `-2` 错误（不校验枚举值） | 几乎不拒帧 |
| L8388~8474 | `0x066718`~`0x06765c` | `JPEG_ORIENTATION` / `QUALITY` / `THUMBNAIL_QUALITY` / `THUMBNAIL_SIZE` | 可选 | Orientation 须 `∈ {0,90,180,270}`；Quality 须 `1..100`；ThumbSize 须在 `availableThumbnailSizes` 内 | ThumbSize: `(0,0),(120,120),(160,90),(160,106),(160,120)` |
| L8487~8508 | `0x067400`~`0x06779c` | `LENS_FOCAL_LENGTH` | 可选 | 浮点精确相等 `fcmp` 对照 `availableFocalLengths` → `Unsupported focal length %f.` | Cam0/2=`5.11`, Cam1=`2.47`, Cam3=`6.95`, Cam4=`2.67` |
| L8532~8545 | `0x067824`~`0x067cd0` | `LENS_FOCUS_DISTANCE` | 可选；`minFocusDist>0 && (controlMode∈{0,3} \|\| afMode==0)` | 先查 `cap` 含 `MANUAL_SENSOR(1)`（若无且 FULL → L8545 `Unsupported manual sensor.` `-19`）；再查 `0.0 <= d <= minFocusDist` → `Unsupported focus distance %f minimum %f.` | Cam0/2/4: `[0.0, 10.0]`；**Cam3(长焦): `[0.0, 2.0]`** |
| L8557~8578 | `0x067e20`~`0x067f40` | `LENS_OPTICAL_STABILIZATION_MODE` | 可选 | 对照 `availableOpticalStabilization` → `Unsupported optical stabilization %d.` | Cam0/2/3: `[0, 1]`；**Cam1/4(超广角): 仅 `[0]`** |
| L8592~8617 | `0x067f54`~`0x068704` | `SCALER_CROP_REGION` | 可选 | 调用 `adjustRectIncludedInArea`（`0x70178`）**自动钳制并 `setScalerCropRegion` 回写**；仅 `maxDigitalZoom < 1.0f` 才返回 false (L8617) | `maxDigitalZoom = 5.0` → **不拒帧** |

### C. ISP / Statistics / OIS / Distortion / HotPixel / Manual Sensor / Edge（L8633 ~ L9283）
| 源码行号 | 地址 | 校验 Key | 必填性 & 门控 | 判定逻辑与报错串 | `pdx206` 实机放行边界 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **L8633~8654** | **`0x068720`~`0x068844`** | **`COLOR_CORRECTION_ABERRATION_MODE`** | 可选 | 对照 `availableAberrationModes` → **`Unsupported aberration mode %d.`** | **全镜头仅 `[0]` (`OFF`)**！下发 `1/2` 必拒 |
| **L8667~8688** | **`0x068854`~`0x068978`** | **`NOISE_REDUCTION_MODE`** | 可选 | 对照 `availableNoiseReductionModes` → **`Unsupported noise reduction mode %d.`** | **全镜头 `[0, 1, 2]`**（**不含 `3=MINIMAL`, `4=ZSL`**！） |
| L8702~8792 | `0x0689e0`~`0x069640` | `TONEMAP_MODE` + `CURVE_B/G/R` | 可选（曲线仅 `tonemapMode==0`） | Mode 对照 `availableToneMapModes` → `Unsupported tonemap mode %d.`；曲线要求 `maxCurvePoints >= 128`（实机=128，恒过） | 全镜头 `[0, 1, 2]`（**不含 `3=GAMMA_VALUE`, `4=PRESET_CURVE`**） |
| L8807~8850 | `0x068bd4`~`0x068dd4` | `CONTROL_AE_LOCK` / `CONTROL_AWB_LOCK` | 可选 | 若 `lock==1` 且 `*LockAvailable==0` 拒帧 | 全镜头均为 `TRUE` → 安全 |
| L8863~8884 | `0x068ee0`~`0x069004` | `SHADING_MODE` | 可选 | 对照 `shading.availableModes` → `Unsupported shading mode %d.` | 全镜头 `[0, 1, 2]` |
| L8897~8918 | `0x06913c`~`0x0692e4` | `STATISTICS_HOT_PIXEL_MAP_MODE` | 可选 | 对照 `availableHotPixelMapModes` → `Unsupported hot pixel map mode %d.` | 后置 `[0, 1]`；前置仅 `[0]` |
| L8931~8952 | `0x0693c8`~`0x069578` | `STATISTICS_LENS_SHADING_MAP_MODE` | 可选 | 对照 `availableLensShadingMapModes` → `Unsupported lensShadingMap mode %d.` | 全镜头 `[0, 1]` |
| **L8965~8986** | **`0x069650`~`0x069770`** | **`STATISTICS_OIS_DATA_MODE` (`0x110011`)** | 可选 | 对照 `availableOisDataModes` → **`Unsupported OisData mode %d.`** (`-22`) | **全 5 镜头仅 `[0]` (`OFF`)！下发 `1(ON)` 必拒** |
| **L8999~9020** | **`0x0697e0`~`0x069924`** | **`DISTORTION_CORRECTION_MODE` (`0x1b0000`)** | 可选 | 对照 `distortionCorrection.availableModes` → **`Unsupported distortion correction mode %d.`** (`-22`) | **全 5 镜头仅 `[0]` (`OFF`)！下发 `1/2` 必拒** |
| **L9034~9055** | **`0x069980`~`0x069b24`** | **`HOT_PIXEL_MODE` (`0x60000`)** | 可选；门控：`hasRAW(w23) \|\| isHwLevelFull()` | 对照 `availableHotPixelModes` → **`Unsupported hot pixel mode %d.`** (`-22`) | **Cam0/2/3/4 仅 `[1, 2]`（无 `0=OFF`!!）下发 `0(OFF)` 必拒！** |
| L9073~9094 | `0x069b28`~`0x069d08` | `LENS_APERTURE` | 可选；`isHwLevelFull() && (aeMode==0 \|\| controlMode∈{0,3})` | `availableApertures.count < 2` 直接跳过 | Cam0/2 count=1 → **跳过，不拒帧** |
| **L9107~9122** | **`0x069d18`~`0x069e28`** | **`SENSOR_EXPOSURE_TIME`** | 可选；`isHwLevelFull() && (aeMode==0 \|\| controlMode∈{0,3})` | 闭区间 `[min, max]` → **`Unsupported sensor exposure time value %lld range (%lld, %lld).`** | **Cam0/2 原厂: `[100000, 1000000000]` (0.1ms ~ 1.0s)**；Step 5 解锁至 **`[20000, 1000000000]` (0.02ms ~ 1.0s)** 并原位钳位 |
| **L9135~9150** | **`0x069e98`~`0x069f94`** | **`SENSOR_FRAME_DURATION`** | 同上 | `val <= maxFrameDuration` → **`Unsupported sensor frame duration value %lld max %lld.`** | **Cam0/2: `<= 1000000000` (1.0s)**（Step 5 已原位钳位） |
| **L9163~9178** | **`0x069ffc`~`0x06a108`** | **`SENSOR_SENSITIVITY`** | 同上 | 闭区间 `[min, max]` → **`Unsupported sensor sensitivity value %d range (%d, %d).`** | **Cam0/2: `[64, 3200]`**（Step 5 已原位钳位） |
| **L9192~9213** | **`0x06a118`~`0x06a23c`** | **`EDGE_MODE`** | 可选；门控：`isHwLevelFull()` | 对照 `availableEdgeModes` → **`Unsupported edge mode %d.`** | **Cam0/2: `[0, 1, 2]`（不含 `3=ZSL`！）** |
| L9226~9248 | `0x06a24c`~`0x06a3a8` | `LENS_FILTER_DENSITY` | 可选；`isHwLevelFull()` | `count <= 1 && [0] == 0.0` 直接跳过 | Cam0/2 为 `[0.0]` → **跳过，不拒帧** |
| L9262~9283 | `0x06a410`~`0x06a534` | `SENSOR_TEST_PATTERN_MODE` | 可选；`isHwLevelFull()` | 对照 `availableTestPatternModes` → `Unsupported sensor test pattern mode %d.` | `[0]` (`OFF`) |

### D. Sony 私有 Vendor Tag 与流配置联动（L9301 ~ L10551）
- 地址 `0x06a538` 起先缓存 `this->mControlMode` (`[x20, #444]`)，随后依次校验约 32 个 `com.sonymobile.*` 私有 tag（含 `objectSelectTrigger/Area`, `faceSelectTrigger/Area`, `bokehStrength`, `faceSmileScoresMode`[需 `faceDetect!=0`], `sceneDetectMode`+`conditionDetectMode`, `tof/rgbcir/eyeDetectMode`, Sony `aeMode/aeRegionMode/afRegionMode`, `awbColorCompensationAb/Gm`, `stillHdrMode`, `stillSkinSmoothLevel`, `powerSaveMode`, `exposureTimeLimit`, Sony `distortionCorrectionMode`, `fusionMode`+`sensitivityHint`, `multiFrameNrMode`, Sony `videoStabilizationMode`, `intelligentActiveTrigger`, `highQualitySnapshotMode`, `vagueControlMode`, `superSlowMode`, `cinemaProfile`, `wbMode/wbCustomTrigger`, `snapshotPrepare/prepareBurstTrigger/targetBurstFrameRate`, `exposureTimeHint`, Sony `focalLength`, `logicalMultiCameraMode`, `wbTemperature`）。
- **全部带 `-ENOENT(-2)` 跳过门控**：GCam 不会下发 Sony 私有 tag，因此正常路径全部跳过；唯一例外是 `0x06df04` 调用的 `validateSonyTagWithStreamConfig()` (`0x070430`)，但其入口要求 `mControlMode == 1` 且 `stillHdrMode != 0` / Sony `aeMode != 0`，对 GCam 恒返回 `true`；`subCropRegion` (L10473~10486) 失败仅打日志不中断。

---

## 3. 两处重点分支的反汇编核验结论

### 3.1 `Unsupported control mode %d`（L7787, `0x065b30`~`0x065bfc`）及周边 3A/AF 校验
1. **精确判定逻辑**：调用 `getControlMode` 读取 `ANDROID_CONTROL_MODE (0x1000f)`，随后读取静态 `android.control.availableModes (0x10026)` 并逐项 `cmp w9, w12` 比对（**非硬编码**）。
2. **命中触发条件**：
   - 全镜头均不支持 `CONTROL_MODE = 4 (USE_EXTENDED_SCENE_MODE)`（Android 11+ 引入，GCam 新版常见）；
   - 前置 Cam 1 额外不支持 `3 (OFF_KEEP_STATE)`；
   - **隐蔽次级坑（L7913）**：Cam 3(长焦)/Cam 4(超广角) 虽在 `availableModes` 中声明了 `3`，但硬件级别为 `LIMITED(0)` 且缺少 `MANUAL_POST_PROCESSING(2)`，会在通过 L7787 后紧接着被 **L7913 `Unsupported capabilities.`** 拦死。
3. **点击对焦相关 Key 核验**：
   - **`CONTROL_AF_TRIGGER` / `CONTROL_AE_PRECAPTURE_TRIGGER`**：**不在 `validateCaptureSettings` 中校验**（`getControlAfTrigger` 仅在后续 `ReqClient3::CapReq::init()` @ `0x0a9170` 中消费）。
   - **`CONTROL_AF_MODE` (L8324)**：仅当 `controlMode ∈ {1,2}` 且 `minFocusDist > 0` 时对照 `[0,1,2,4,3]`（不支持 `5=EDOF`）；注意若请求中未带 `CONTROL_AF_MODE` 且 `controlMode == 1`，会在 L7930 报错 `Getting ControlAfMode failed.`。
   - **`CONTROL_AF_REGIONS` (L8344)**：仅在 `afMode != 0` 时校验 `count <= 32`，**不校验矩形坐标或权重**（若出现点击对焦在 `validateCaptureSettings` 阶段崩，必不是 `AF_TRIGGER` 或 `AF_REGIONS` 坐标导致，而是同帧携带的 `CONTROL_MODE` / `CAPTURE_INTENT` / `AE_TARGET_FPS_RANGE` / `OIS_DATA_MODE` / `DISTORTION_CORRECTION_MODE` / `ABERRATION_MODE` 等触发拒帧）。

### 3.2 `Unsupported OisData mode %d`（L8986, `0x069644`~`0x069770`）及高风险次级拒帧点预警
修复 `STATISTICS_OIS_DATA_MODE = 1 -> 0` 后，同一函数（含前置与紧随其后的分支）对 **HDR+ 增强 / RAW Burst / 点击对焦** 存在以下 **高风险次级拒帧点**（按命中概率从高到低）：

| 风险等级 | 行号 & 报错串 | 涉及 Request Key | `pdx206` 硬边界 | GCam 触发场景 |
| :--- | :--- | :--- | :--- | :--- |
| **P0 极高** | **L9055** `Unsupported hot pixel mode %d.` | `HOT_PIXEL_MODE` (`0x60000`) | 后置仅 `[1, 2]`（**无 `0=OFF`!**） | HDR+E / RAW 帧常设 `HOT_PIXEL_MODE = 0 (OFF)`，紧跟在 OIS 检查 2 步之后！ |
| **P0 极高** | **L9020** `Unsupported distortion correction mode %d.` | `DISTORTION_CORRECTION_MODE` (`0x1b0000`) | 全镜头仅 `[0]` (`OFF`) | 紧跟在 OIS 检查之后，若下发 `1(FAST)` 或 `2(HQ)` 立即拒帧 |
| **P0 极高** | **L9122 / L9150 / L9178** `Unsupported sensor exposure time / frame duration / sensitivity` | `SENSOR_EXPOSURE_TIME` / `FRAME_DURATION` / `SENSITIVITY` | Cam0/2 在 `aeMode==0 \|\| controlMode∈{0,3}` 时硬校验：**曝光 `0.1ms~1.0s`、帧时长 `<=1.0s`、ISO `64~3200`**（Step 5 已钳位并解锁曝光下限至 `0.02ms`） | **HDR+ 增强手动包围曝光帧（`AE_MODE=OFF`）必经！** |
| **P0 极高** | **L7818** `Unsupported capture intent %d.` | `CONTROL_CAPTURE_INTENT` (`0x1000d`) | 全镜头无 REPROCESSING 能力，**`5 (ZSL)` 100% 拒帧** | GCam ZSL / HDR+ 预览或抓拍模板下发 `ZERO_SHUTTER_LAG(5)` |
| **P1 高** | **L8688 / L9213** `Unsupported noise reduction / edge mode %d.` | `NOISE_REDUCTION_MODE` / `EDGE_MODE` | 均仅 `[0, 1, 2]`（**无 `MINIMAL(3)` / `ZSL(4)` / `EDGE_ZSL(3)`**） | GCam ZSL / HDR+E 请求常见下发 `NR=4(ZSL)` 或 `EDGE=3(ZSL)` |
| **P1 高** | **L8056** `Unsupported ControlPostRawSensitivityBoostRange %d.` | `CONTROL_POST_RAW_SENSITIVITY_BOOST` | 后置仅 **`[100, 100]`** | HDR+E 若通过 PostRawBoost 提亮（`>100`）必拒 |
| **P1 高** | **L8654** `Unsupported aberration mode %d.` | `COLOR_CORRECTION_ABERRATION_MODE` | 全镜头仅 `[0]` (`OFF`) | 若下发 `1(FAST)` / `2(HQ)` 必拒 |
| **P1 高** | **L8253** `Unsupported target fps range (%d, %d).` | `CONTROL_AE_TARGET_FPS_RANGE` | 仅 `(1,X)` 与 `(X,X)`（`X∈{10,15,24,25,30,60}`） | 若 GCam 下发 `(7,30)/(12,30)/(15,30)/(24,30)/(30,60)` 必拒 |
| **P2 中** | **L8724** `Unsupported tonemap mode %d.` | `TONEMAP_MODE` | 仅 `[0, 1, 2]`（无 `3/4`） | 若下发 `GAMMA_VALUE(3)` / `PRESET_CURVE(4)` 必拒 |
| **P2 中** | **L8539 / L8578 / L7913** | `LENS_FOCUS_DISTANCE` / `LENS_OIS_MODE` / `CONTROL_MODE=3` | Cam3 焦距上限 `2.0`；Cam1/4 无 OIS(`仅[0]`)；Cam3/4 下 `CONTROL_MODE=3` 触发 L7913 | 多摄切换或手动对焦越界 |

**已排除的伪风险（实测汇编确认不会拒帧）**：
- `CONTROL_AE_MODE`：超界时 HAL 自动回退并重写为 `1(ON)`（L8103），不拒帧。
- `CONTROL_AWB_REGIONS`：因 `maxRegions.awb == 0 < 1`，数量检查被跳过，不拒帧。
- `SCALER_CROP_REGION`：`adjustRectIncludedInArea` 自动钳制回写，不拒帧。
- `LENS_APERTURE` / `LENS_FILTER_DENSITY`：单值配置直接跳过循环，不拒帧。
